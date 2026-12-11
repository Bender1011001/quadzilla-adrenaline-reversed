#!/usr/bin/env python3
"""Trace the calculated gear, slip and converter-lock responses over time."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from emulate_arm_exception_frames import AIC, DISPATCH, VECTORS, ExceptionReplay, SHA

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from x2com_crc import add_crc

GPIO, SPI_RPR, SPI_RCR = 0xFFFFF43C, 0xFFFE0100, 0xFFFE0104
USART_TPR, USART_TCR = 0xFFFC0108, 0xFFFC010C
RXB0, RXB1, READY = 0x2005C4, 0x200AB4, 0x81C
EFFECTIVE_SPEED, RPM = 0x2005D7, 0x2005EC
LOCK_ACTIVE, LOCK_RESET, LOCK_READY, LOCK_COUNT = 0x200AD6, 0x200AD7, 0x200AD8, 0x200778
RESPONSES = {8: 0x200BC3, 32: 0x200BD0, 39: 0x200BCF, 40: 0x200BCE}


class DrivetrainReplay(ExceptionReplay):
    def __init__(self, raw):
        self.running = False
        super().__init__(raw)
        self.put(AIC + 0x110, 4)
        self.pending = None
        self.candidates = []
        self.started = False
        self.admission = []
        self.transmissions = []

    def byte(self, address):
        return self.cpu.mem_read(address, 1)[0]

    def code(self, cpu, address, size, user):
        if not self.running or self.target is not None:
            return super().code(cpu, address, size, user)
        if address == DISPATCH:
            if self.started:
                cpu.emu_stop()
            self.started = True
        if address == 0x476C:
            score = self.reg("R0")
            self.candidates.append({"full": score if score < 0x80000000 else score - 0x100000000,
                                    "byte": score & 255})
        if address == 0x6028:
            self.admission.append(self.reg("R0"))

    def write(self, cpu, access, address, size, value, user):
        if not self.running or self.target is not None:
            return super().write(cpu, access, address, size, value, user)
        if address == SPI_RCR:
            self.pending = (self.word(SPI_RPR), value)
        if address == USART_TCR and value:
            start = self.word(USART_TPR)
            self.transmissions.append({"site": hex(self.reg("PC")), "address": hex(start),
                                       "frame": bytes(cpu.mem_read(start, value)).hex()})

    def foreground(self, pins=READY):
        self.put(GPIO, pins)
        self.running = True
        self.started = False
        self.candidates.clear()
        self.transmissions.clear()
        sp = self.reg("SP")
        self.cpu.emu_start(DISPATCH | 1, 0x3F00, count=16000)
        if (self.reg("PC"), self.reg("SP")) != (DISPATCH, sp):
            raise ValueError("the original control cycle did not return to the dispatcher")

    def capture(self, address, data):
        pins = 0x814 if address == RXB0 else 0x80C
        self.foreground(pins)
        if self.pending != (address, len(data)):
            raise ValueError("completed capture data requires an original SPI descriptor")
        self.cpu.mem_write(address, data)
        self.pending = None
        self.foreground(pins)
        self.foreground()

    def receive_setting(self, frame):
        self.cpu.mem_write(self.word(0x2007E8), frame)
        self.put(0x200AFD, 1, 1)
        self.admission.clear()
        self.foreground()
        if self.admission != [1]:
            raise ValueError(f"original receive path did not admit the complete frame: {self.admission}")

    def drivetrain_settings(self, tenths):
        # Variable-width AID 226 counts five value bytes including the count.
        frame = add_crc(bytes((0x17, 226, 5, 0, 4)) + struct.pack("<H", tenths))
        self.receive_setting(frame)
        expected_bits, = struct.unpack("<I", struct.pack("<f", tenths / 10))
        if self.cpu.mem_read(0x2006E6, 2) != bytes((0, 4)) or self.word(0x2006E8) != expected_bits:
            raise ValueError("complete ordinary AID 226 value did not reach the working configuration")
        return {"circumference_tenths": tenths, "working_f32_bits": hex(expected_bits)}

    def state(self):
        return {"rpm": self.word(RPM), "corrected_speed": self.byte(EFFECTIVE_SPEED),
                "active": self.byte(LOCK_ACTIVE), "reset": self.byte(LOCK_RESET), "ready": self.byte(LOCK_READY),
                "count": self.word(LOCK_COUNT), "candidates": self.candidates.copy()}

    def callbacks(self, count):
        target = self.word(VECTORS + 4 * 14)
        saved = self.reg("CPSR")
        ready_stores = []
        for number in range(1, count + 1):
            self.exception_writes.clear()
            self.invoke_exception(True, target, saved, DISPATCH)
            if (self.reg("PC"), self.reg("CPSR")) != (DISPATCH, saved):
                raise ValueError(f"TC2 callback {number} did not return to the dispatcher")
            ready_stores.extend({"callback": number, "site": w["site"], "value": w["value"]}
                                for w in self.exception_writes if int(w["address"], 0) == LOCK_READY)
        self.target = None
        return ready_stores

    def readback(self, label):
        state = self.state()
        aids, count, frame = 0x201000, 0x201100, 0x201200
        self.cpu.mem_write(aids, bytes(RESPONSES))
        self.put(count, len(RESPONSES), 1)
        values = {str(aid): self.byte(address) for aid, address in RESPONSES.items()}
        expected = bytes(value for aid, address in RESPONSES.items() for value in (aid, self.byte(address)))
        for i, argument in enumerate((frame, 5, aids, count)):
            self.set_reg(f"R{i}", argument)
        self.set_reg("LR", 0x3F00)
        sp = self.reg("SP")
        self.cpu.emu_start(0x7D81, 0x3F00, count=10000)
        if (self.reg("PC"), self.reg("SP"), self.reg("R0"), self.byte(count)) != (0x3F00, sp, len(expected), 0):
            raise ValueError("original response reader did not emit the four requested AID values")
        if bytes(self.cpu.mem_read(frame, len(expected))) != expected:
            raise ValueError("original response payload differs from the staged drivetrain fields")
        return {"step": label, **state, "reply_values": values}


def wheel_speed(high_byte):
    return bytes.fromhex("00 c7 ea f1 00 08 00 fe") + bytes((high_byte, 0, 0, 0, 0, 0))


def original_rpm():
    return b"\0" + struct.pack("<4H", 1800, 0, 1500, 4800)


def coefficient_cases(raw):
    rows = []
    cases = ((957, ((58, 0, 23), (58, 0, 23), (58, 0, 23))),
             (1209, ((58, 0, 23), (58, 3, 3), (74, 0, 24))))
    for tenths, expected in cases:
        replay = DrivetrainReplay(raw)
        replay.capture(RXB0, original_rpm())
        replay.capture(RXB1, wheel_speed(96))
        initial = replay.readback("before_aid_226")
        setting = replay.drivetrain_settings(tenths)
        retained = replay.readback("after_aid_226_before_new_speed")
        replay.capture(RXB1, wheel_speed(96))
        updated = replay.readback("after_new_speed")
        readbacks = [initial, retained, updated]
        actual = tuple(tuple(r["reply_values"][aid] for aid in ("8", "39", "40")) for r in readbacks)
        if actual != expected:
            raise ValueError(f"unexpected speed, lock and slip across AID 226 update to {tenths}: {actual}")
        rows.append({"setting": setting, "readbacks": readbacks})
    return rows


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    replay = DrivetrainReplay(raw)
    replay.capture(RXB0, original_rpm())
    replay.capture(RXB1, wheel_speed(10))
    rows = [replay.readback("corrected_5_mph_initial")]
    if rows[0]["candidates"] != [{"full": value, "byte": value & 255} for value in (149, 322, 512, 787)]:
        raise ValueError("original capture did not reach the documented narrowed ratio scores")
    if replay.callbacks(20001) or replay.word(LOCK_COUNT) != 20001 or replay.byte(LOCK_READY):
        raise ValueError("drivetrain threshold timer expired too soon")
    replay.foreground()
    rows.append(replay.readback("corrected_5_mph_before_expiry"))
    stores = replay.callbacks(1)
    if stores != [{"callback": 1, "site": "0x6e14", "value": "0x1"}] or replay.word(LOCK_COUNT) != 20002:
        raise ValueError("original TC2 callback did not produce the expiry at 20,002")
    rows.append(replay.readback("expiry_before_foreground_refresh"))
    replay.foreground()
    rows.append(replay.readback("corrected_5_mph_after_expiry"))
    replay.capture(RXB1, wheel_speed(12))
    rows.append(replay.readback("corrected_6_mph_clears_lock"))
    expected = [(5, 3, 0, 0)] * 3 + [(5, 3, 1, 0), (6, 3, 0, 100)]
    actual = [tuple(row["reply_values"].values()) for row in rows]
    if actual != expected or rows[-1]["ready"] or not rows[-1]["reset"]:
        raise ValueError(f"unexpected original drivetrain readback or timer state: {actual}")
    return {"format": "quadzilla-drivetrain-readback-v1", "raw_sha256": SHA, "initial_capture_rpm": 1200,
            "first_expiry_callback": 20002, "expiry_store": stores[0], "readbacks": rows,
            "aid_226_updates": coefficient_cases(raw),
            "limits": ["The replay supplies ordinary completed SPI records, startup readiness and selected ADC/SPI status. Ratio settings use the image's defaults.",
                       "TC2 arrivals are supplied between foreground calls. Original IRQ entry, callback, scoring and response reader execute.",
                       "AID names are the V2 Dodge profile labels. Installed speed, converter behavior and elapsed time remain unmeasured."]}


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
        parser.exit(1, f"Drivetrain replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"timer_readbacks": len(report["readbacks"]), "aid_226_cases": len(report["aid_226_updates"]),
               "expiry_callback": report["first_expiry_callback"],
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked drivetrain timer and setting readbacks. Evidence: {args.output}")


if __name__ == "__main__":
    main()
