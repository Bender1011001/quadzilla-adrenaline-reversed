#!/usr/bin/env python3
"""Trace ordinary boost and EGT defuel updates to the pump timer request."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import struct

from emulate_drivetrain_readback import RXB0, RXB1, SHA, add_crc
from emulate_hidden_setting_readbacks import HiddenReplay


class BackdownReplay(HiddenReplay):
    def __init__(self, raw):
        super().__init__(raw)
        self.applied = None
        self.adjusted = None
        self.timer = None
        self.stores = []

    def code(self, cpu, address, size, user):
        super().code(cpu, address, size, user)
        if self.running and self.target is None:
            if address == 0x5328:
                self.applied = self.reg("R0")
            elif address == 0x533A:
                self.adjusted = self.reg("R6")
            elif address == 0x538A:
                self.timer = self.reg("R1")

    def write(self, cpu, access, address, size, value, user):
        super().write(cpu, access, address, size, value, user)
        if self.running and self.target is None and address in (0x200BCD, 0xFFFA001C):
            self.stores.append({"site": hex(self.reg("PC")), "address": hex(address), "value": value})

    def foreground(self, *args, **kwargs):
        self.applied = self.adjusted = self.timer = None
        self.stores.clear()
        super().foreground(*args, **kwargs)

    def apply_settings(self, values):
        self.receive_setting(add_crc(bytes((0x11 + len(values),)) + values))

    def observe(self):
        return {"cycle_counter": self.word(0x200470), "egt_candidate": self.byte(0x200427),
                "boost_candidate": self.byte(0x200429), "aid_13_response": self.request(13, 1, 0x200BCD)[0],
                "applied_stretch": self.applied, "after_backdown": self.adjusted,
                "tc0_rc_argument": self.timer, "observed_stores": self.stores.copy()}


def defuel_values(egt, boost):
    return bytes((81, boost, 23, 150, egt)) + struct.pack("<H", 1200)


def run_case(raw, egt, boost):
    replay = BackdownReplay(raw)
    control_settings = bytes((15, 11, 9, 5, 85)) + struct.pack("<H", 1600)
    control_settings += bytes((104,)) + struct.pack("<H", 3700) + bytes((110, 50, 0))
    replay.apply_settings(control_settings)
    replay.apply_settings(defuel_values(egt, boost))
    if (replay.byte(0x2006D3), replay.byte(0x2006D7)) != (boost, egt):
        raise ValueError("original boost and EGT settings did not reach working storage")

    replay.capture(RXB0, b"\0" + struct.pack("<4H", 1800, 0, 1500, 12800))
    replay.capture(RXB1, bytes.fromhex("00 67 88 03 00 08 00 fa 00 00 00 00 00 00"))
    replay.capture(RXB1, bytes.fromhex("00 c7 ea f6 00 08 00 70 20 00 00 00 00 00"))
    for _ in range(32):
        replay.analog()
        replay.foreground()
    inputs = {"egt_average": replay.word(0x2008A8), "boost_word": replay.word(0x20044C),
              "rpm": replay.word(0x2005EC), "pedal": replay.word(0x2005F0)}
    if tuple(inputs.values()) != (1305, 32, 3200, 100):
        raise ValueError(f"supplied ADC and CAN records did not produce the expected inputs: {inputs}")
    replay.put(0x200470, 248)
    steps = []
    for expected_count in (249, 250, 251):
        if expected_count == 251:
            replay.apply_settings(defuel_values(0, 0))
            if replay.byte(0x2006D3) or replay.byte(0x2006D7):
                raise ValueError("ordinary update did not disable both working flags")
        else:
            replay.foreground()
        steps.append(replay.observe())
    replay.put(0x200470, 499)
    replay.foreground()
    steps.append(replay.observe())

    selected = 4 if egt or boost else 0
    for row, count, (e, b) in zip(steps, (249, 250, 251, 500), ((0, 0), (4 * egt, 4 * boost), (4 * egt, 4 * boost), (0, 0)), strict=True):
        decrease = selected if count in (250, 251) else 0
        stretch = 400 - (400 * decrease // 100)
        rc = 24 * stretch + 3
        actual = (row["cycle_counter"], row["egt_candidate"], row["boost_candidate"], row["aid_13_response"],
                  row["applied_stretch"], row["after_backdown"], row["tc0_rc_argument"])
        if actual != (count, e, b, decrease, 400, stretch, rc):
            raise ValueError(f"unexpected backdown or pump timer values at count {count}: {actual}")
        writes = [{"site": "0x6fa6", "address": "0xfffa001c", "value": rc}]
        if count in (250, 500):
            writes.insert(0, {"site": "0x5234", "address": "0x200bcd", "value": decrease})
        if row["observed_stores"] != writes:
            raise ValueError(f"expected the original backdown and RC writes at count {count}")
    return {"initial_egt_defuel_enabled": bool(egt), "initial_boost_defuel_enabled": bool(boost), "inputs": inputs, "steps": steps}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-backdown-signal-path-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, egt, boost) for egt, boost in itertools.product((0, 1), repeat=2)],
            "limits": ["Original reset, complete settings, ADC/CAN captures, backdown, reader and timer-store code execute.",
                       "The host supplies completed receive data, ADC-ready state, an idle TC0 clock status and explicit counter values before two decision boundaries.",
                       "RC stores are MCU register values. Pump wiring, pulse width and effects on a truck are unmeasured."]}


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
        parser.exit(1, f"Backdown replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "observed_cycles": sum(len(c["steps"]) for c in report["cases"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked four defuel settings combinations. Evidence: {args.output}")


if __name__ == "__main__":
    main()
