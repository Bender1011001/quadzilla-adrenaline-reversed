#!/usr/bin/env python3
"""Compare original working updates with independent response storage."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from audit_store_context_coverage import audit as store_coverage
from emulate_adc_pipeline import table_value
from emulate_drivetrain_readback import DrivetrainReplay, READY, SHA

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from x2com_crc import add_crc

TABLES = {
    10: (0x200BC5, 1, ((0x200AFF, 1),), bytes((20,))),
    64: (0x200B1C, 1, ((0x2006F6, 1),), bytes((1,))),
    80: (0x200BDE, 2, ((0x2006D1, 1), (0x2006D2, 1)), bytes((3, 5))),
    82: (0x200BE2, 2, ((0x2006D5, 1), (0x2006D6, 1)), bytes((7, 9))),
    151: (0x200BE7, 3, ((0x2006DA, 1), (0x2006DC, 2)), bytes.fromhex("01 23 01")),
}
EGT_RING, EGT_AVERAGE, EGT_GATE = 0x200934, 0x2008A8, 0x200721
RATIO_WORDS, RATIO_RESPONSE = (0x200748, 0x20074C), 0x200BD6


class HiddenReplay(DrivetrainReplay):
    def request(self, aid, width, response):
        buffer, ids, count = 0x201200, 0x201000, 0x201100
        self.put(ids, aid, 1)
        self.put(count, 1, 1)
        for index, value in enumerate((buffer, 5, ids, count)):
            self.set_reg(f"R{index}", value)
        self.set_reg("LR", 0x3F00)
        self.cpu.emu_start(0x7D81, 0x3F00, count=3000)
        output = bytes(self.cpu.mem_read(buffer, 1 + width))
        expected = bytes((aid,)) + self.cpu.mem_read(response, width)
        if self.reg("PC") != 0x3F00 or self.reg("R0") != len(expected) or output != expected:
            raise ValueError(f"ordinary table-2 read did not return AID {aid}")
        return list(output[1:])

    def send(self, aid, data):
        frame = add_crc(bytes((0x12 + len(data), aid)) + data)
        self.cpu.mem_write(self.word(0x2007E8), frame)
        self.put(0x200AFD, 1, 1)
        self.admission.clear()
        self.foreground(READY)
        if self.admission != [1]:
            raise ValueError(f"original receive path did not admit AID {aid}")

    def analog(self):
        self.put(0xFFFD801C, 0xF8)
        for index, sample in enumerate((670, 500, 640, 200, 400)):
            self.put(0xFFFD803C + 4 * index, sample)
        self.put(EGT_GATE, 1, 1)


def working(replay, fields):
    return [int.from_bytes(replay.cpu.mem_read(a, width), "little") for a, width in fields]


def run_case(raw, aid):
    replay = HiddenReplay(raw)
    response, width, fields, data = TABLES[aid]
    previous = replay.request(aid, width, response)
    initial_working = working(replay, fields)
    gauge = None
    if aid == 10:
        initial_sample = table_value(raw, 4, 500, 0, initial_working[0])
        replay.cpu.mem_write(EGT_RING, struct.pack("<32I", *([initial_sample] * 32)))
        replay.analog()
        replay.foreground()
        initial_gauge = replay.word(EGT_AVERAGE)
        # ADC polling runs before ingest. The updated offset first reaches the next sample.
        replay.analog()
        replay.send(aid, data)
        same_cycle = replay.word(EGT_AVERAGE)
        replay.analog()
        replay.foreground()
        after = replay.word(EGT_AVERAGE)
        if (initial_gauge, same_cycle, after) != (initial_sample, initial_sample, initial_sample + 20 // 32):
            raise ValueError("AD4 update did not obey the original ADC-before-ingest order")
        ring_last = replay.word(EGT_RING + 31 * 4)
        if ring_last != initial_sample + 20:
            raise ValueError("new AD4 value did not reach the next averaged sample")
        # Supply 31 further ordinary EOC passes to see the filtered response reach its new level.
        for _ in range(31):
            replay.analog()
            replay.foreground()
        after_samples = replay.request(75, 2, 0x200BC6)
        if int.from_bytes(bytes(after_samples), "little") != initial_sample + 20:
            raise ValueError("filtered EGT response did not reach the updated value")
        gauge = {"aid": 75, "average_before": initial_gauge, "average_in_update_cycle": same_cycle,
                 "first_post_update_sample": ring_last, "average_after_first_new_sample": after,
                 "readback_after_32_new_samples": int.from_bytes(bytes(after_samples), "little")}
    elif aid == 64:
        for address, bits in zip(RATIO_WORDS, (0x40C00000, 0x40000000), strict=True):
            replay.put(address, bits)
        replay.foreground()
        initial_ratio = replay.request(181, 3, RATIO_RESPONSE)
        replay.send(aid, data)
        final_ratio = replay.request(181, 3, RATIO_RESPONSE)
        if initial_ratio != [3, 0, 0] or final_ratio != [0, 0, 0] or any(replay.word(a) for a in RATIO_WORDS):
            raise ValueError("the changed hidden setting did not clear the accumulators before ratio readback")
        gauge = {"aid": 181, "ratio_before": 3, "ratio_after": 0}
    else:
        replay.send(aid, data)
    after = replay.request(aid, width, response)
    new_working = working(replay, fields)
    expected = list(data) if aid != 151 else [data[0], int.from_bytes(data[1:], "little")]
    if (new_working, after) != (expected, previous) or new_working == initial_working:
        raise ValueError(f"working and response paths did not stay separate for AID {aid}")
    evidence = [store_coverage(target=response + offset, width=1) for offset in range(width)]
    stores = sorted({r["site"] for row in evidence for r in row["overlap_candidates_under_recorded_contexts"]},
                    key=lambda s: int(s, 0))
    return {"aid": aid, "before_working": initial_working, "after_working": new_working,
            "response_address": hex(response), "before_reply": previous, "after_reply": after,
            "scoped_response_store_sites": stores, "downstream": gauge}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    dispatch = json.loads((Path(__file__).resolve().parents[2] / "audit/data/aid_validation_dispatch.json").read_bytes())
    for aid, (response, _, _, _) in TABLES.items():
        row = dispatch["rows"][aid]
        if row["aid"] != aid or row["profile_names"] or int(row["response_pointer"], 0) != response:
            raise ValueError("hidden AID or response pointer differs from the verified table")
    return {"format": "quadzilla-hidden-setting-readbacks-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, aid) for aid in TABLES],
            "limits": ["These IDs are absent from all bundled profiles. The host supplies complete received values for the module's ordinary frame path.",
                       "Original reset, receive, handler, control and response reader execute. No mobile tune activation or live traffic was performed.",
                       "AD4 samples and individual gates are supplied; the AID 181 accumulators are seeded to finite values.",
                       "General staging aliases, startup on installed flash, physical inputs and app readback behavior remain open."]}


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
        parser.exit(1, f"Hidden setting replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "recorded_aids": list(TABLES), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked five hidden setting readbacks. Evidence: {args.output}")


if __name__ == "__main__":
    main()
