#!/usr/bin/env python3
"""Compare the CAN-fuel and pump-timer decisions at the ordinary RPM limit."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_drivetrain_readback import RXB0, RXB1, SHA, add_crc
from emulate_hidden_setting_readbacks import HiddenReplay


class RpmLimitReplay(HiddenReplay):
    def __init__(self, raw):
        self.watching = False
        self.decisions = []
        self.writes = []
        super().__init__(raw)

    def code(self, cpu, address, size, user):
        super().code(cpu, address, size, user)
        if self.watching and address in (0x4B76, 0x5356, 0x538A):
            self.decisions.append({"site": hex(address), "r0": self.reg("R0"), "r1": self.reg("R1"),
                                   "r2": self.reg("R2"), "r5": self.reg("R5")})

    def write(self, cpu, access, address, size, value, user):
        super().write(cpu, access, address, size, value, user)
        if self.watching and address in (0xFFFA001C, 0x200788):
            self.writes.append({"site": hex(self.reg("PC")), "address": hex(address), "value": value})


def run_case(raw, limit, rpm, busy, expected_term, expected_scalar):
    replay = RpmLimitReplay(raw)
    settings = bytes((15, 11, 9, 5, 85)) + struct.pack("<H", 1600)
    settings += bytes((104,)) + struct.pack("<H", limit) + bytes((110, 50, 0))
    replay.receive_setting(add_crc(bytes((0x11 + len(settings),)) + settings))
    reply = replay.request(104, 2, 0x200BFF)
    if int.from_bytes(bytes(reply), "little") != limit:
        raise ValueError(f"the original module did not echo the configured limit {limit}")
    replay.capture(RXB0, b"\0" + struct.pack("<4H", 1800, 0, 1500, 4 * rpm))
    replay.capture(RXB1, bytes.fromhex("00 67 88 03 00 08 00 fa 00 00 00 00 00 00"))
    replay.put(0xFFFA0020, 0x10000 if busy else 0)
    replay.watching = True
    replay.foreground()
    replay.watching = False
    if replay.word(0x2005EC) != rpm or replay.word(0x200594) != limit or replay.word(0x2005F0) != 100:
        raise ValueError("expected the original RPM, pedal and limit inputs")
    expected_sites = ["0x4b76", "0x5356"] + (["0x538a"] if rpm <= limit else [])
    if [r["site"] for r in replay.decisions] != expected_sites:
        raise ValueError(f"RPM gates followed unexpected branches for {rpm} with limit {limit}")
    if (replay.decisions[0]["r2"], replay.decisions[1]["r0"], replay.decisions[1]["r5"], replay.word(0x200600)) != (
        expected_term, limit, rpm, expected_scalar
    ):
        raise ValueError("unexpected scalar or pump limit comparison operands")
    accepted = rpm <= limit and not busy
    writes = [{"site": "0x53b0", "address": "0x200788", "value": int(accepted)}]
    if accepted:
        writes.insert(0, {"site": "0x6fa6", "address": "0xfffa001c", "value": 5379})
    if replay.writes != writes:
        raise ValueError("original TC0 register writes differ from the RPM and clock-status gates")
    return {"limit": limit, "captured_rpm": rpm, "tc0_clock_running": busy,
            "can_fuel_percentage_term": expected_term, "calculated_can_fuel_word": expected_scalar,
            "pump_write_admitted": accepted, "stored_timer_rc": replay.word(0xFFFA001C),
            "decisions": replay.decisions, "stores": replay.writes}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    settings = ((3200, 3199, False, 119, 3981), (3200, 3200, False, 0, 1818),
                (3200, 3201, False, 0, 1818), (3200, 3200, True, 0, 1818),
                (3700, 3201, False, 120, 3999), (3700, 3699, False, 219, 4095),
                (3700, 3700, False, 0, 1818), (3700, 3701, False, 0, 1818))
    return {"format": "quadzilla-rpm-limit-gates-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, *case) for case in settings],
            "limits": ["Configured values and completed RPM/pedal records enter the original receive and capture paths.",
                       "Original control and timer paths execute with supplied idle/running TC0 status and startup readiness.",
                       "The calculated fuel word feeds the separate CAN output routine. These fixtures do not require transmission or report ECM response.",
                       "The MCU timer stores do not measure pump behavior, pulse width or an actual RPM limit."]}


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
        parser.exit(1, f"RPM limit replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "rc_writes_admitted": sum(c["pump_write_admitted"] for c in report["cases"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked eight RPM limit combinations. Evidence: {args.output}")


if __name__ == "__main__":
    main()
