#!/usr/bin/env python3
"""Connect an ordinary high-idle setting to the delayed CAN output path."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from emulate_drivetrain_readback import DrivetrainReplay, READY, RXB0, RXB1, SHA
from emulate_arm_exception_frames import DISPATCH, VECTORS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from x2com_crc import add_crc

TC2_SOURCE = 14
LATCH, ACTIVE, FRESH = 0x20042C, 0x20042D, 0x20071E
TIMER_ACTIVE, TIMER_RESET, TIMER_EVENT = 0x200719, 0x20071A, 0x20071B
IDLE_DELAY = 10000
TIMER_LIMIT, TIMER_COUNT = 0x200730, 0x200784
ACCUMULATOR, DELTA, FUEL_WORD = 0x200478, 0x20047C, 0x200600
SPI_TPR, SPI_TCR, TXB2 = 0xFFFE0108, 0xFFFE010C, 0x2006C0


class IdleReplay(DrivetrainReplay):
    def __init__(self, raw):
        self.txb2 = []
        self.idle_results = []
        self.idle_step = 0
        super().__init__(raw)

    def code(self, cpu, address, size, user):
        if self.running and self.target is None and address == 0x5306:
            self.idle_results.append(self.reg("R0"))
        super().code(cpu, address, size, user)

    def write(self, cpu, access, address, size, value, user):
        super().write(cpu, access, address, size, value, user)
        if self.running and self.target is None and address == SPI_TCR and self.word(SPI_TPR) == TXB2:
            data = bytes(cpu.mem_read(TXB2, value))
            if len(data) != 9 or data[0] != 0x45:
                raise ValueError("unexpected TXB2 load command")
            self.txb2.append({"foreground_step": self.idle_step, "site": hex(self.reg("PC")),
                              "d0_d1_word": int.from_bytes(data[1:3], "little"), "value": data.hex()})

    def foreground(self, pins=READY):
        self.idle_step += 1
        super().foreground(pins)

    def snapshot(self, label):
        state = {"step": label, "foreground_step": self.idle_step, "state": self.byte(LATCH),
                 "active": self.byte(ACTIVE), "fresh": self.byte(FRESH), "timer_limit": self.word(TIMER_LIMIT),
                 "timer_count": self.word(TIMER_COUNT), "timer_event": self.byte(TIMER_EVENT),
                 "timer_active": self.byte(TIMER_ACTIVE), "timer_reset": self.byte(TIMER_RESET),
                 "accumulator": self.word(ACCUMULATOR), "previous_delta": self.word(DELTA),
                 "fuel_word": self.word(FUEL_WORD), "new_accumulator_returns": self.idle_results.copy()}
        self.idle_results.clear()
        return state

    def high_idle(self, enabled):
        # AID 153 has a fixed three-byte payload. Use the ordinary 1-second setting.
        frame = add_crc(bytes((0x15, 153, enabled, 1, 0)))
        self.cpu.mem_write(self.word(0x2007E8), frame)
        self.put(0x200AFD, 1, 1)
        self.admission.clear()
        self.foreground()
        if self.admission != [1] or self.byte(0x2006E2) != enabled or self.word(0x2006E4) & 0xFFFF != 1:
            raise ValueError("original receive dispatcher did not apply the high-idle setting")

    def timer_callbacks(self, count):
        pointer = self.word(VECTORS + 4 * TC2_SOURCE)
        saved = self.reg("CPSR")
        events = []
        for index in range(1, count + 1):
            self.exception_writes.clear()
            self.invoke_exception(True, pointer, saved, DISPATCH)
            if (self.reg("PC"), self.reg("CPSR")) != (DISPATCH, saved):
                raise ValueError(f"TC2 callback {index} did not return")
            events.extend({"index": index, "site": w["site"], "value": w["value"]}
                          for w in self.exception_writes if int(w["address"], 0) == TIMER_EVENT)
        self.target = None
        return events


def capture_rpm():
    return b"\0" + struct.pack("<4H", 1800, 0x2211, 1500, 800 * 4)


def run_case(raw, enabled):
    replay = IdleReplay(raw)
    replay.capture(RXB0, capture_rpm())
    replay.high_idle(enabled)
    steps = [replay.snapshot("after_setting")]
    if steps[0]["state"] != enabled or steps[0]["timer_limit"] != enabled * IDLE_DELAY:
        raise ValueError("setting did not produce the expected timed state")
    if replay.timer_callbacks(IDLE_DELAY + 1):
        raise ValueError("high-idle timer event occurred before its strict comparison")
    replay.foreground()
    steps.append(replay.snapshot("one_callback_before_threshold"))
    event = replay.timer_callbacks(1)
    if event != ([{"index": 1, "site": "0x6e8a", "value": "0x1"}] if enabled else []):
        raise ValueError("expected only the enabled timer to expire on callback 10,002")
    for store in event:
        store["index"] += IDLE_DELAY + 1
    replay.foreground()
    steps.append(replay.snapshot("first_control_after_threshold"))
    if steps[-1]["active"] or steps[-1]["fresh"] != enabled or steps[-1]["state"] != 3 * enabled:
        raise ValueError("the completion step did not defer the active result by one cycle")

    # Another ordinary RPM record gives the CAN output path a new pending flag.
    replay.capture(RXB0, capture_rpm())
    steps.append(replay.snapshot("rpm_capture_after_threshold"))
    for _ in range(4):
        replay.foreground()
    steps.append(replay.snapshot("after_output_cycle"))

    pedal_record = bytes.fromhex("00 67 88 03 00 08 00 03 00 00 00 00 00 00")
    replay.capture(RXB1, pedal_record)
    steps.append(replay.snapshot("nonzero_pedal"))
    if steps[-1]["state"] or steps[-1]["active"] or steps[-1]["fuel_word"] != 1800:
        raise ValueError("the normal pedal update did not clear high-idle activity")
    return {"setting_enabled": bool(enabled), "expiry_stores": event, "steps": steps, "txb2": replay.txb2}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    cases = [run_case(raw, enabled) for enabled in (0, 1)]
    off, on = cases
    if off["steps"][3]["accumulator"] or on["steps"][3]["accumulator"] != 410:
        raise ValueError("only the enabled case should accumulate the fresh 400 RPM delta")
    if off["txb2"] or [r["d0_d1_word"] for r in on["txb2"]] != [2210]:
        raise ValueError("expected the enabled case to stage the adjusted D0–D1 word exactly once")
    return {"format": "quadzilla-high-idle-timer-v1", "raw_sha256": SHA, "cases": cases,
            "limits": ["Ordinary completed settings and SPI data, readiness and timer arrivals are supplied in memory.",
                       "Original reset, foreground, expiry IRQ and SPI staging instructions execute.",
                       "CAN delivery, elapsed delay, pump and engine response are unmeasured."]}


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
        parser.exit(1, f"High-idle replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "txb2_counts": [len(c["txb2"]) for c in report["cases"]],
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked two high-idle setting and timer cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
