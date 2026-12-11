#!/usr/bin/env python3
"""Replay data consumers of three unaligned code-address-like windows."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from audit_remaining_literals import literal_target
from emulate_control_responses import ResponseRunner, defaults
from emulate_vector_table_alias import prepare_vector_case, read_scalar_cell
from emulate_startup_init import SHA

ROOT = Path(__file__).resolve().parents[2]
BASE = 0x4000


def word_load(raw, site, expected_address, relocation=0):
    opcode = struct.unpack_from("<H", raw, site - BASE)[0]
    address = literal_target(site, "thumb", opcode)
    if address != expected_address:
        raise ValueError(f"unexpected PC-relative literal target at {site:#x}")
    value = struct.unpack_from("<I", raw, address - BASE)[0]
    return {"site": hex(site + relocation), "address": hex(address + relocation),
            "size": 4, "value": hex(value)}


def response_literals(raw):
    loads = [word_load(raw, 0x54C0, 0x5674), word_load(raw, 0x54C2, 0x5678)]
    runner = ResponseRunner(raw)
    reads = []

    def read(cpu, access, address, size, value, user):
        pc = cpu.reg_read(runner.arm.UC_ARM_REG_PC)
        bits = int.from_bytes(cpu.mem_read(address, size), "little")
        reads.append({"site": hex(pc), "address": hex(address), "size": size, "value": hex(bits)})

    runner.cpu.hook_add(runner.uc.UC_HOOK_MEM_READ, read, begin=0x5674, end=0x567B)
    cases = []
    for name, values, expected_reads in (
        ("zero_denominator", defaults(multiplier0=0, multiplier1=0), loads),
        ("nonzero_denominator", defaults(), loads[1:]),
    ):
        reads.clear()
        result = runner.sample(values)
        if reads != expected_reads:
            raise ValueError(f"unexpected ratio literal reads for {name}: {reads}")
        expected = result["expected"]
        aid147_bytes = [result["actual_bytes"][hex(address)] for address in (0x200BD2, 0x200BD3)]
        cases.append({"case": name, "multipliers": [values["multiplier0"], values["multiplier1"]],
                      "loads": reads.copy(), "denominator_bits": expected["ratio_denominator_bits"],
                      "appended_sample": expected["sample"], "aid147_bytes": aid147_bytes})
    return {"source_word_addresses": ["0x5674", "0x5678"], "word_loads": loads, "cases": cases}


def scalar_and_flash(raw):
    count, table, source = struct.unpack_from("<III", raw, 0x96C4 - BASE)
    helper_count, helper, helper_source = struct.unpack_from("<III", raw, 0x96DC - BASE)
    if (count, table, source, helper_count, helper, helper_source) != (
        2208, 0x200000, 0x96E8, 164, 0x200C84, 0xB114
    ):
        raise ValueError("unexpected startup data/helper descriptors")
    relocation = helper - helper_source
    loads = [word_load(raw, 0xB12A, 0xB184, relocation), word_load(raw, 0xB150, 0xB188, relocation)]
    offset = 0x96FA - source
    scalar_cases = []
    flash_cases = []
    for mode in ("match", "different_image_prefix"):
        cpu, arm, before, after, evidence = prepare_vector_case(raw, mode)
        if before[offset:offset + 4] != raw[0x96FA - BASE:0x96FE - BASE]:
            raise ValueError("the original initializer did not copy the four scalar cells")
        cells = []
        for index in range(offset, offset + 4):
            row, column = divmod(index, 20)
            result = read_scalar_cell(cpu, arm, row, column)
            if result["scalar_cell_after"] != after[index]:
                raise ValueError(f"unexpected scalar table contents for {mode}, offset {index}")
            cells.append({"row": row, "column": column, "before": before[index],
                          "signed_at_load": result["scalar_cell_signed"], "load": result["scalar_reads"][0],
                          "scalar_r0": hex(result["scalar_return"])})
        writes = [write for write in evidence["vector_writes"]
                  if write["address"] in ("0xffffff60", "0xffffff64")]
        if writes != ([] if mode == "match" else [
            {"site": "0x200c9c", "address": "0xffffff60", "size": 4, "value": loads[0]["value"]},
            {"site": "0x200cc8", "address": "0xffffff64", "size": 4, "value": "0x5a000001"},
        ]):
            raise ValueError(f"unexpected flash-register trace for {mode}: {writes}")
        scalar_cases.append({"case": mode, "scratch_word_writes": evidence["ram_word_writes"], "cells": cells})
        flash_cases.append({"case": mode, "synthetic_mmio_writes": writes})
    return ({"descriptor": "0x96c4", "runtime_window": hex(table + offset),
             "load_site": "0x4e82", "cases": scalar_cases},
            {"descriptor": "0x96dc", "source_word_addresses": ["0xb184", "0xb188"],
             "source_load_sites": ["0xb12a", "0xb150"], "runtime_word_loads": loads, "cases": flash_cases})


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    discovery = json.loads((ROOT / "audit/data/execution_discovery_audit.json").read_bytes())
    if discovery["raw_sha256"] != SHA:
        raise ValueError("the execution-discovery evidence has a different source hash")
    scanned = {entry["source"]: entry for entry in discovery["code_address_data_windows"]}
    response = response_literals(raw)
    scalar, flash = scalar_and_flash(raw)
    windows = []
    for address, use, evidence in ((0x5676, "binary32_overlap", response),
                                   (0x96FA, "scalar_signed_cells", scalar),
                                   (0xB185, "flash_literal_overlap", flash)):
        candidate = scanned[hex(address)]
        initial = raw[address - BASE:address - BASE + 4]
        if int.from_bytes(initial, "little") != int(candidate["value"], 0) or candidate["pc_literal_load_sites"]:
            raise ValueError(f"the discovery classification at {address:#x} has changed")
        windows.append({"source": hex(address), "bytes_le": initial.hex(), "apparent_word": candidate["value"],
                        "compatible_thumb_start": candidate["source_target"], "checked_use": use,
                        "consumer_evidence": evidence})
    return {"format": "quadzilla-code-address-window-consumers-v1", "raw_sha256": SHA, "windows": windows,
            "limits": ["Original response slice and scalar calls use controlled state.",
                       "The vector comparison sees supplied page-zero memory and a synthetic MMIO map.",
                       "The traces establish these data consumers and add no execution entry.",
                       "Live startup state, hardware writes, physical outputs and exhaustive indirect reachability remain open."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(1, f"Window replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"windows": [row["source"] for row in report["windows"]], "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked {len(summary['windows'])} windows. Evidence: {args.output}")


if __name__ == "__main__":
    main()
