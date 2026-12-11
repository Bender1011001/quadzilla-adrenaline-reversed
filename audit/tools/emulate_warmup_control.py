#!/usr/bin/env python3
"""Trace an ordinary warmup update through the original receive and control cycle."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from audit_capture_signal_flow import IMAGE_BASE, INITIALIZED_SOURCE, SRAM_BASE
from audit_store_context_coverage import audit as store_coverage
from emulate_aid255_control_admission import AdmissionControlRunner
from emulate_integer_runtime import SHA
from x2com_crc import add_crc

ROOT = Path(__file__).resolve().parents[2]
CONFIG = 0x2006CC
WINDOW = CONFIG + 3
LATCH = 0x20042F
MIRROR = 0x200BDC


def window_evidence(raw):
    def word(address):
        return struct.unpack_from("<I", raw, address - IMAGE_BASE)[0]

    if [word(a) for a in (0x96C4, 0x96C8, 0x96CC)] != [0x8A0, SRAM_BASE, INITIALIZED_SOURCE]:
        raise ValueError("initialized-data copy descriptor differs")
    source = INITIALIZED_SOURCE + WINDOW - SRAM_BASE
    initial = raw[source - IMAGE_BASE:source - IMAGE_BASE + 4]
    discovery = json.loads((ROOT / "audit/data/execution_discovery_audit.json").read_bytes())
    if discovery["raw_sha256"] != SHA:
        raise ValueError("discovery report has a different source identity")
    window = next(x for x in discovery["code_address_data_windows"] if int(x["source"], 0) == source)
    if initial != bytes.fromhex("008c0000") or window["value"] != hex(int.from_bytes(initial, "little")):
        raise ValueError("warmup window differs")
    roles = ("warmup enable", "warmup limit", "first AID 80 byte", "second AID 80 byte")
    fields = []
    for offset, (role, store) in enumerate(zip(roles, ("0x6294", "0x62b0", "0x631c", "0x6330"))):
        address = WINDOW + offset
        report = store_coverage(target=address, width=1)
        sites = [r["site"] for r in report["overlap_candidates_under_recorded_contexts"]]
        if sites != [store, "0x853c"]:
            raise ValueError(f"reconcile new writer evidence for {address:#x}: {sites}")
        fields.append({"address": hex(address), "initial": initial[offset], "role": role, "writers": sites,
                       "unresolved_store_contexts": report["no_contextual_global_bound"]})
    return {"discovery": window, "initialized_bytes": initial.hex(), "components": fields}


class WarmupRunner(AdmissionControlRunner):
    def __init__(self, raw):
        super().__init__(raw)
        self.cpu.mem_map(0x10F000, 0x1000)
        self.field_reads = []
        self.cpu.hook_add(self.uc.UC_HOOK_MEM_READ, self.watch_read,
                          begin=WINDOW, end=WINDOW + 3)

    def watch_read(self, cpu, access, address, size, value, user):
        site = cpu.reg_read(self.arm.UC_ARM_REG_PC)
        data = bytes(cpu.mem_read(address, size)).hex()
        self.field_reads.append({"site": hex(site), "address": hex(address), "width": size, "bytes": data})

    def put(self, address, value, width=1):
        self.cpu.mem_write(address, value.to_bytes(width, "little"))

    def run(self, entry, args=()):
        for i, value in enumerate(args):
            self.cpu.reg_write(getattr(self.arm, f"UC_ARM_REG_R{i}"), value)
        self.invoke(entry)
        return self.regs(1)[0]

    def seed(self):
        self.sample(dict(capture=2000, percent=50, clock_enabled=False, source=5, base=1200))
        for address, value in ((0x200728, 0xFFFA0080), (0x2007E8, 0x2007F0),
                               (0xFFFFF43C, 0x818), (0xFFFE0010, 0x30)):
            self.put(address, value, 4)
        for address in (0x2005DE, 0x200AD2, 0x200AFD, 0x200792, 0x200AC4, 0x200BCD):
            self.put(address, 0)
        self.cpu.mem_write(0x200B17, bytes(self.cpu.mem_read(0x2006F4, 2)))

    def restore(self, saved):
        supplied = bytearray(self.cpu.mem_read(CONFIG, 44))
        supplied[0] = 0xA5 if saved else 0
        supplied[3:7] = bytes((1, 160, 11, 22))
        self.cpu.mem_write(0x10FF00, bytes(supplied))
        self.field_reads.clear()
        self.global_writes.clear()
        self.run(0x5F14)
        working = list(self.cpu.mem_read(WINDOW, 4))
        expected = [1, 160, 11, 22] if saved else [0, 140, 0, 0]
        mirror = list(self.cpu.mem_read(MIRROR, 4))
        writes = [row["site"] for row in self.global_writes if WINDOW <= int(row["address"], 0) < WINDOW + 4]
        if working != expected or mirror != expected or writes != (["0x853c"] * 4 if saved else []):
            raise ValueError(f"restore/mirror for accepted={saved} differs: {working}, {mirror}, {writes}")
        return {"accepted_saved_block": saved, "working": working, "startup_mirror": mirror,
                "working_store_sites": writes, "field_reads": self.field_reads.copy()}

    def read_values(self):
        result = {}
        for aid, expected in ((9, 2), (79, 3), (80, 3), (154, 0)):
            self.put(0x201000, aid)
            self.put(0x201100, 1)
            count = self.run(0x7D80, (0x201200, 5, 0x201000, 0x201100))
            outstanding = self.byte(0x201100)
            if (count, outstanding) != (expected, int(not expected)):
                raise ValueError(f"unexpected table-2 result for AID {aid}: {count}, {outstanding}")
            result[str(aid)] = {"length": count, "outstanding": outstanding,
                                "value": list(self.cpu.mem_read(0x201201, count - 1)) if count else []}
        return result

    def cycle(self, name, temperature, setting=None, boost=5):
        self.global_writes.clear()
        self.field_reads.clear()
        self.receive_returns.clear()
        self.visited.clear()
        self.timer_calls.clear()
        self.timer_writes.clear()
        self.put(0x2005F4, temperature, 4)
        self.put(0x2005DB, boost)
        if setting is not None:
            enable, limit = setting
            message = struct.pack("<BBBH", 0x15, 154, enable, limit)
            self.cpu.mem_write(self.word(0x2007E8), add_crc(message))
            self.put(0x200AFD, 1)
        self.run(0x76CC)
        if self.receive_returns != ([1] if setting is not None else [0]):
            raise ValueError(f"{name}: unexpected original receive result {self.receive_returns}")
        timing_writes = [row for row in self.global_writes if row["address"] == "0x200604"]
        return {"name": name, "coolant_working_word": temperature, "boost_fixture": boost,
                "boost_working_word": self.word(0x20044C),
                "warmup_update": setting, "rx_status": self.receive_returns[0],
                "warmup_working_bytes": list(self.cpu.mem_read(WINDOW, 2)),
                "latch": list(self.cpu.mem_read(LATCH, 4)), "reported_aid9": self.byte(0x200BC4),
                "cycle_selector": self.byte(0x20078F), "tc0_write_admitted": bool(self.timer_writes),
                "timing_source_writes": timing_writes,
                "scalar_sample_read": 0x4E82 in self.visited,
                "field_reads": self.field_reads.copy()}


def run_scenarios(runner):
    runner.seed()
    initial = runner.restore(saved=False)
    runner.run(0x47B0, (1,))
    disabled = runner.cycle("disabled_sets_ready", 100)
    readbacks_before = runner.read_values()
    cold = runner.cycle("enable_at_cold_coolant", 100, [1, 140])
    # Exercise the reset helper called by startup and dispatcher reinitialization.
    runner.run(0x47B0, (1,))
    baseline = runner.cycle("cold_after_reset", 100)
    between = runner.cycle("raise_live_limit_past_cached_limit", 150, [1, 180])
    loaded = runner.cycle("meet_live_limit_at_boost_gate", 180, boost=15)
    ready = runner.cycle("meet_live_limit_below_boost_gate", 180)
    retained = runner.cycle("cool_again_ready_retained", 100)
    readbacks_after = runner.read_values()
    runner.run(0x47B0, (1,))
    reset = runner.cycle("cool_after_explicit_reset", 100)
    cases = [disabled, cold, baseline, between, loaded, ready, retained, reset]
    expected_latches = [[120, 0, 1, 0], [120, 0, 1, 0], [140, 0, 0, 0], [140, 1, 0, 1],
                        [140, 1, 0, 1], [140, 1, 1, 1], [140, 1, 1, 1], [180, 0, 0, 0]]
    for index, (case, expected) in enumerate(zip(cases, expected_latches)):
        is_ready = bool(expected[2])
        timing_sites = [row["site"] for row in case["timing_source_writes"]]
        actual = (case["latch"], case["reported_aid9"], case["cycle_selector"],
                  case["tc0_write_admitted"], timing_sites, case["scalar_sample_read"])
        reference = (expected, 5 if is_ready else 0xE4, 50 if is_ready else 0, is_ready,
                     ["0x5278"] if is_ready else ["0x5278", "0x4cc2"], index in (5, 6))
        if actual != reference:
            raise ValueError(f"{case['name']}: expected {reference}, observed {actual}")
    if any(readbacks_before[a] != readbacks_after[a] for a in ("79", "80", "154")):
        raise ValueError("ordinary warmup update unexpectedly refreshed the startup mirror")
    runner.seed()
    restored = runner.restore(saved=True)
    all_reads = [*initial["field_reads"], *restored["field_reads"],
                 *(read for case in cases for read in case["field_reads"])]
    if not all_reads or any(read["width"] != 1 for read in all_reads):
        raise ValueError("unexpected access width in the initialized/warmup configuration window")
    return {"startup_default": initial, "startup_with_supplied_saved_config": restored,
            "cases": cases, "readbacks_before": readbacks_before, "readbacks_after": readbacks_after,
            "readbacks_after_restore": runner.read_values()}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    runner = WarmupRunner(raw)
    result = run_scenarios(runner)
    return {"format": "quadzilla-warmup-control-v1", "raw_sha256": SHA,
            "window": window_evidence(raw), **result,
            "limits": ["Ordinary complete updates delivered through completed receive buffers in the emulator",
                       "Original startup restore helper, foreground cycles, reset helper and AID value reader",
                       "Supplied coolant working words and initialized bounded control fixture",
                       "No device traffic, persistence programming, actual timer movement or vehicle output"]}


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
        parser.exit(1, f"Warmup replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    count = len(report["cases"])
    summary = {"cycles": count, "window": report["window"]["discovery"]["source"], "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{count} original warmup-control cycles. Evidence: {args.output}")


if __name__ == "__main__":
    main()
