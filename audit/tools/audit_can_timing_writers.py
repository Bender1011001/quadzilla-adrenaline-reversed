#!/usr/bin/env python3
"""Bound the ordinary CAN timing producers and replay their raw-copy endpoints."""
import argparse
import hashlib
import json
from pathlib import Path

from audit_remaining_literals import literal_target
from audit_store_context_coverage import audit as store_coverage
from emulate_spi_state_machine import StateRunner
from emulate_startup_init import SHA
from emulate_warmup_control import WarmupRunner
from model_scalar_telemetry import caller_store

ROOT = Path(__file__).resolve().parents[2]
CAPTURED = 0x2005E8
TIMING = 0x200604
CAP = 0x200450
MAX_KNOT = 0x200468


def writer_evidence(raw):
    def evidence(name):
        data = json.loads((ROOT / "audit/data" / f"{name}.json").read_bytes())
        if data["raw_sha256"] != SHA:
            raise ValueError(f"image identity differs in {name}")
        return data

    source = evidence("generic_writer_footprints")
    defaults = next(row for row in evidence("control_helper_emulation")["suites"] if row["entry"] == "0x4384")
    knot_default = next(w["value"] for w in defaults["examples"][0]["writes"] if int(w["address"], 0) == MAX_KNOT)
    contract = next(row for row in evidence("remaining_update_emulation")["scalar_contracts"] if row["aid"] == 141)
    if int(contract["derived_word"], 0) != MAX_KNOT or (knot_default, contract["maximum"]) != (3200, 300):
        raise ValueError("return to the working AID 141 knot evidence")
    maximum_knot = 128 * contract["maximum"] // 10
    mode_cap = 0xF00
    maximum_cap = max(knot_default, maximum_knot, mode_cap)
    calculated_bound = [caller_store(0, 0), caller_store(0xFFFFFFFF, maximum_cap)]
    words = []
    for address, expected_sites in (
        (CAPTURED, ["0x5ad4", "0x853c"]),
        (TIMING, ["0x4cc2", "0x5278", "0x853c"]),
        (CAP, ["0x4da0", "0x4ebe", "0x4fa4", "0x853c"]),
        (MAX_KNOT, ["0x457e", "0x4de6", "0x65a6", "0x853c"]),
    ):
        evidence = store_coverage(target=address)
        writes = evidence["overlap_candidates_under_recorded_contexts"]
        initial_offset = 0x96E8 - 0x4000 + address - 0x200000
        initial = int.from_bytes(raw[initial_offset:initial_offset + 4], "little")
        if initial != 0 or [row["site"] for row in writes] != expected_sites:
            raise ValueError(f"reconcile initial value or scoped writers at {address:#x}")
        for interval in source["byte_domain_union"]:
            start, end = (int(interval[key], 0) for key in ("start", "end_exclusive"))
            if start < address + 4 and address < end:
                raise ValueError(f"resolved staging stores now overlap {address:#x}")
        words.append({"address": hex(address), "initial_word": initial,
                      "writer_sites": writes, "unresolved_general_contexts": evidence["no_contextual_global_bound"]})
    # LDR the captured-word and output addresses at the actual copy site.
    for site, address in ((0x4C9C, CAPTURED), (0x4CA0, TIMING)):
        opcode = int.from_bytes(raw[site - 0x4000:site - 0x4000 + 2], "little")
        target = literal_target(site, "thumb", opcode)
        if target is None or int.from_bytes(raw[target - 0x4000:target - 0x4000 + 4], "little") != address:
            raise ValueError(f"unexpected copy literal at {site:#x}")
    return {"words": words, "resolved_staging_footprint": "audit/data/generic_writer_footprints.json",
            "ordinary_staging_overlap": False, "captured_range": [0, 65535],
            "ordinary_max_knot_default": knot_default, "ordinary_max_knot_update_max": maximum_knot,
            "calculated_timing_range": calculated_bound, "copy_timing_range": [0, 65535]}


def run_endpoints(raw):
    cases = []
    packer = StateRunner(raw)
    for captured in (0, 0x100, 0x8000, 0xFFFF):
        runner = WarmupRunner(raw)
        runner.seed()
        runner.restore(saved=False)
        # The fixture supplies a completed RXB0 transfer and resets the warmup
        # latch with enable set. The original capture, control and copy execute.
        runner.put(0x2005DE, 2)
        runner.put(0x2005D6, 1)
        runner.cpu.mem_write(0x2005C4, bytes(5) + captured.to_bytes(2, "little") + b"\x40\x1f")
        runner.put(0x2006CF, 1)
        runner.run(0x47B0, (1,))
        control = runner.cycle("cold_rxb0", 100)
        stores = control["timing_source_writes"]
        if [row["site"] for row in stores] != ["0x5278", "0x4cc2"] or any(row["size"] != 4 for row in stores):
            raise ValueError("expected computed timing then latch-zero capture copy")
        computed, copied = (int(row["value"], 0) for row in stores)
        if not 1024 <= computed <= 3840 or (copied, runner.word(CAPTURED), runner.word(TIMING)) != (captured,) * 3:
            raise ValueError(f"original capture and timing stores disagree for {captured}")
        # A separate original state-2 call preserves the actual timing value
        # and supplies its own ordinary transmit flags and synthetic status.
        result = packer.state_case("pack_timing", state=2, status=0x30, pins=0x804, signed_word=copied)
        encoded = bytes.fromhex(result["packet"])[5:7]
        if result["state_out"] != 5 or encoded != captured.to_bytes(2, "little"):
            raise ValueError(f"TXB2 staging did not preserve the captured timing word {captured}")
        cases.append({"captured_d4_d5": captured, "timing_stores": stores,
                      "staged_d4_d5_le": encoded.hex(), "tx_state_out": result["state_out"]})
    return cases


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-can-timing-writer-bounds-v1", "raw_sha256": SHA,
            "scope": writer_evidence(raw), "cases": run_endpoints(raw),
            "limits": ["Writer comparisons use the normal callers, intact frames, documented pointers and SRAM mapping.",
                       "Bounds apply to the two reviewed operational paths. Initialized output and captured words are zero.",
                       "The endpoint replay uses supplied completed RXB0 data, warmth and a controlled transmit call.",
                       "Physical CAN traffic, receiver interpretation, interrupts and arbitrary indirect writes are unmeasured."]}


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
        parser.exit(1, f"CAN timing replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"writers_checked_for_words": len(report["scope"]["words"]), "cases": len(report["cases"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{summary['cases']} CAN timing cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
