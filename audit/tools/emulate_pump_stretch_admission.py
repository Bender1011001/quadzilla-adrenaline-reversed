#!/usr/bin/env python3
"""Join ordinary settings and CAN captures to the conditional pump timer write."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import struct
import sys

from audit_store_context_coverage import audit as store_coverage
from emulate_startup_table_lifetime import prepare_startup_case, SHA

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from model_stretch_arithmetic import applied_value
from x2com_crc import add_crc

DISPATCH, PIO_STATUS = 0x78E4, 0xFFFFF43C
SPI_RPR, SPI_RCR = 0xFFFE0100, 0xFFFE0104
RXB0, RXB1, TC0_RC = 0x2005C4, 0x200AB4, 0xFFFA001C
STRETCH_TABLE, STRETCH_LENGTH, CLAMP_ENABLE = 0x200190, 260, 0x2006EC
TABLE_SOURCE, ENABLE_SOURCE = 0x9878, 0x9DD4


def writer_evidence(raw):
    table = raw[TABLE_SOURCE - 0x4000:TABLE_SOURCE - 0x4000 + STRETCH_LENGTH]
    default_enable = raw[ENABLE_SOURCE - 0x4000]
    if (len(table), min(table), max(table), default_enable) != (260, 0, 100, 0):
        raise ValueError("unexpected startup stretch table or clamp enable")
    table_words = range(STRETCH_TABLE, STRETCH_TABLE + STRETCH_LENGTH, 4)
    other_fields = ((CLAMP_ENABLE, 1), (0x200590, 4), (0x20058C, 1), (0x2005F0, 4), (0x200BCD, 1))
    fields = [(address, 4) for address in table_words] + list(other_fields)
    coverage = {}
    for address, width in fields:
        row = store_coverage(target=address, width=width)
        if any(w["overlaps_within_that_scope"] for w in row["separate_bounded_witnesses"]):
            raise ValueError(f"a resolved staging store overlaps {address:#x}")
        coverage[address] = [w["site"] for w in row["overlap_candidates_under_recorded_contexts"]]
    if any(coverage[address] != ["0x853c"] for address in table_words):
        raise ValueError("reconcile a new scoped stretch-table writer")
    return {"stretch_table": {"source": hex(TABLE_SOURCE), "runtime": hex(STRETCH_TABLE), "bytes": len(table),
                              "range": [min(table), max(table)], "scoped_store_sites": ["0x853c"]},
            "clamp_enable_default": default_enable, "clamp_enable_source": hex(ENABLE_SOURCE),
            "other_scoped_store_sites": {hex(a): coverage[a] for a, _ in other_fields},
            "unresolved_general_store_sites": row["no_contextual_global_bound"]}


def run_case(raw, saved_enable, rpm, pedal, requested):
    import unicorn

    cpu, arm, _, _ = prepare_startup_case(raw, {"vector_match": True, "config_accepted": saved_enable is not None,
                                                "pin17": 0, "spi_ready": True})
    if saved_enable is not None:
        cpu.mem_write(0x10FF00 + CLAMP_ENABLE - 0x2006CC, bytes([saved_enable]))
    # Apply five normal settings through the original CRC and AID update path.
    update = bytes((15, 11, 9, 5, 85)) + struct.pack("<H", requested) + bytes((104,)) + struct.pack("<H", 3700)
    update += bytes((110, 50, 0))
    frame = add_crc(bytes((0x11 + len(update),)) + update)
    rpm_data = b"\0" + struct.pack("<4H", 1800, 0, 1500, 4 * rpm)
    pedal_data = bytes.fromhex("00 67 88 03 00 08 00") + bytes((pedal, 0, 0, 0, 0, 0, 0))
    records = (("rpm", RXB0, 0x814, rpm_data), ("pedal", RXB1, 0x80C, pedal_data))
    steps = [("setting_update", 0x81C, None, None)]
    for name, destination, pins, data in records:
        steps.extend(((name + "_arm", pins, (destination, len(data)), None),
                      (name, pins, None, (destination, data)), (name + "_release", 0x81C, None, None)))
    steps.extend((f"settled_{i}", 0x81C, None, None) for i in range(4))
    observed, descriptors, writes, admissions = [], [], [], []
    wait_released = False
    pending = None
    current = None

    def get(address, width=1):
        return int.from_bytes(cpu.mem_read(address, width), "little")

    def put(address, value, width=1):
        cpu.mem_write(address, value.to_bytes(width, "little"))

    def reg(name):
        return cpu.reg_read(getattr(arm, "UC_ARM_REG_" + name))

    def code(_, address, size, user):
        nonlocal wait_released, pending, current
        if address == 0x7836 and not wait_released:
            put(0x200718, 1)
            wait_released = True
        if address == DISPATCH:
            if len(observed) == len(steps):
                cpu.emu_stop()
                return
            name, pins, _, completed = steps[len(observed)]
            current = {"step": name, "clamp_flag": get(CLAMP_ENABLE)}
            observed.append(current)
            put(PIO_STATUS, pins, 4)
            if completed:
                destination, data = completed
                if pending != (destination, len(data)):
                    raise ValueError(f"{name} did not follow its original DMA descriptor")
                cpu.mem_write(destination, data)
                pending = None
            if name == "setting_update":
                cpu.mem_write(get(0x2007E8, 4), frame)
                put(0x200AFD, 1)
        if address == 0x6028:
            admissions.append(reg("R0"))
        if address == 0x4A94:
            row, column, percent = (reg(r) for r in ("R0", "R1", "R2"))
            if not (0 <= row < 20 and 0 <= column < 13):
                raise ValueError("ordinary stretch lookup outside its initialized table")
            at = STRETCH_TABLE + 13 * row + column
            current["stretch_inputs"] = {"step": get(0x200433), "residue": get(0x200434), "captured": get(0x2005F0, 4),
                                         "minimum": get(0x20058C), "low": get(0x20058B), "high": get(0x20058A),
                                         "requested": get(0x200590, 4), "table_byte": get(at), "percent": percent}
            current["rpm_word"] = get(0x2005EC, 4)
        if address == 0x5328:
            current["applied_stretch"] = reg("R0")
        if address == 0x533A:
            current["backdown"] = get(0x200BCD)
            current["after_backdown"] = reg("R6")
        if address == 0x536A:
            current["optional_clamp_entered"] = True
        if address == 0x5380:
            current["upper_clamp_executed"] = True
        if address == 0x538A:
            current["timer_argument"] = reg("R1")
            current["final_stretch"] = reg("R6")

    def read(_, access, address, size, value, user):
        if address == 0xFFFC0000:
            put(address, 0, 4)

    def write(_, access, address, size, value, user):
        nonlocal pending
        if address == SPI_RCR and current is not None:
            pending = (get(SPI_RPR, 4), value)
            expected = steps[len(observed) - 1][2]
            if pending != expected:
                raise ValueError(f"unexpected SPI descriptor {pending} during {current['step']}")
            descriptors.append({"step": current["step"], "destination": hex(pending[0]), "count": value})
        if address == TC0_RC and current is not None:
            writes.append({"site": hex(reg("PC")), "step": current["step"], "value": value})

    cpu.hook_add(unicorn.UC_HOOK_CODE, code)
    cpu.hook_add(unicorn.UC_HOOK_MEM_READ, read)
    cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, write)
    cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x13)
    cpu.reg_write(arm.UC_ARM_REG_SP, 0x203000)
    cpu.emu_start(0x77B9, 0x3F00, count=80000)
    actual_settings = (get(0x200590, 4), get(0x200594, 4), get(0x20058C))
    expected_settings = (min(2200, max(800, requested)), 3700, 50)
    if reg("PC") != DISPATCH or not wait_released or len(observed) != len(steps) or pending:
        raise ValueError(f"original startup/control sequence stopped at {reg('PC'):#x}")
    if admissions != [1] + [0] * (len(steps) - 1) or actual_settings != expected_settings:
        raise ValueError(f"ordinary setting admission changed: {admissions}, {actual_settings}")
    if get(0x2005EC, 4) != rpm or get(0x2005F0, 4) != min(4 * pedal // 10, 100):
        raise ValueError("original CAN parser did not produce the supplied RPM and pedal")
    if bytes(cpu.mem_read(STRETCH_TABLE, STRETCH_LENGTH)) != raw[TABLE_SOURCE - 0x4000:TABLE_SOURCE - 0x4000 + STRETCH_LENGTH]:
        raise ValueError("the original stretch table did not retain its initial bytes")
    timer_cycles = []
    for cycle in observed:
        if cycle["clamp_flag"] != (saved_enable or 0):
            raise ValueError("original clamp enable differs from startup configuration")
        i = cycle["stretch_inputs"]
        stretch = applied_value(**i)
        expected = stretch - stretch * cycle["backdown"] // 100
        if (cycle["applied_stretch"], cycle["after_backdown"]) != (stretch, expected) or not 0 <= expected <= 2200:
            raise ValueError("original stretch or derate differs from the bounded model")
        clamp = bool(cycle.get("optional_clamp_entered"))
        if "timer_argument" not in cycle:
            continue
        if clamp != bool(cycle["rpm_word"] >= 3200 and cycle["clamp_flag"]):
            raise ValueError("optional clamp admission disagrees with its two gates")
        if clamp:
            expected = min(2730, max(410, expected))
        if cycle.get("upper_clamp_executed") or cycle["final_stretch"] != expected or cycle["timer_argument"] != 24 * expected + 3:
            raise ValueError("ordinary TC0 argument differed from the predicted stretch")
        timer_cycles.append({**cycle, "optional_clamp_entered": clamp})
    expected_writes = [{"site": "0x6fa6", "step": c["step"], "value": c["timer_argument"]} for c in timer_cycles]
    if not timer_cycles or writes != expected_writes:
        raise ValueError("expected each admitted TC0 request to write through the original idle-timer path")
    return {"config_source_enable": saved_enable, "rpm": rpm, "pedal_data_byte": pedal,
            "ordinary_update_frame": frame.hex(), "working_settings": list(actual_settings),
            "spi_descriptors": descriptors, "foreground_iterations": len(observed),
            "maximum_pre_clamp_stretch": max(c["after_backdown"] for c in observed),
            "first_timer_request": timer_cycles[0], "write_events": writes}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    evidence = writer_evidence(raw)
    cases = [run_case(raw, enable, rpm, pedal, request) for (enable, rpm), (pedal, request) in
             itertools.product(((None, 3200), (0, 3200), (1, 3199), (1, 3200)), ((100, 800), (250, 2200)))]
    return {"format": "quadzilla-pump-stretch-admission-v1", "raw_sha256": SHA,
            "writer_evidence": evidence, "cases": cases,
            "limits": ["Configuration bytes outside the image and peripheral readiness are supplied.",
                       "The startup continuation and full foreground cycles execute original code; the startup wait release is supplied.",
                       "Normal completed iQuad and SPI receive data are supplied. No physical bus, timer or pump is modeled.",
                       "The bounds require stable, intact ordinary writers and table values. Alternate stores, remap and interrupts remain scoped separately."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print a compact result as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(1, f"Pump stretch replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    cases = report["cases"]
    summary = {"cases": len(cases), "tc0_writes": sum(len(c["write_events"]) for c in cases),
               "clamp_cases": sum(c["first_timer_request"]["optional_clamp_entered"] for c in cases),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked {len(cases)} ordinary setting and capture schedules. Evidence: {args.output}")


if __name__ == "__main__":
    main()
