#!/usr/bin/env python3
"""Check ordinary vehicle speed, RPM and pedal publication with original bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from audit_capture_signal_flow import IMAGE_BASE, INITIALIZED_SOURCE, SRAM_BASE
from emulate_capture_parser import A, expected, ParserRunner
from emulate_control_scalar_integration import IntegrationRunner
from emulate_integer_runtime import SHA

SPEED = 0x2005D7
PEDAL = 0x2005F0
RPM = 0x2005EC
TIRE = 0x2006E8
CAPTURE_RAW = 0x2005E4
CAPTURE_TIMING = 0x2005E8
RESPONSE = {5: (0x200BC0, 1), 8: (0x200BC3, 1), 78: (0x200BCB, 2)}
COEFFICIENTS = (0x42BF3333, 0x42D20000)


class SignalRunner(IntegrationRunner):
    def __init__(self, raw):
        super().__init__(raw)
        self.parser = ParserRunner(raw)
        self.arg_trace = None
        self.previous_speed_reads = []

    def trace(self, cpu, address, size, user):
        super().trace(cpu, address, size, user)
        if address == 0x46D0:
            self.arg_trace = self.regs(2)
        elif address in (0x529C, 0x549C):
            self.previous_speed_reads.append({"site": hex(address), "response": self.byte(0x200BC3)})

    def run_parser(self, buffer, content):
        capture = self.parser
        coefficient = self.cpu.mem_read(TIRE, 4)
        changes = tuple((TIRE + i, value) for i, value in enumerate(coefficient))
        result = capture.sample("signal", kind=buffer, frame=bytes(content), changes=changes)
        for row in result["writes"]:
            address = A + int(row["offset"], 0)
            if address in (SPEED, PEDAL, RPM, CAPTURE_RAW, CAPTURE_TIMING):
                self.cpu.mem_write(address, int(row["value"], 0).to_bytes(row["size"], "little"))
        return result["writes"]

    def readback(self):
        self.cpu.reg_write(self.arm.UC_ARM_REG_LR, 0x3F00)
        aids = sorted(RESPONSE)
        self.cpu.mem_write(0x201000, bytes(aids))
        self.cpu.mem_write(0x201100, bytes((len(aids),)))
        result = self.call(0x7D80, [0x201200, 5, 0x201000, 0x201100])
        expected_payload = b"".join(bytes((aid,)) + self.cpu.mem_read(*RESPONSE[aid]) for aid in aids)
        if result != {"status": "returned", "r0": len(expected_payload)} or self.byte(0x201100):
            raise ValueError(f"original reply reader did not return all three AIDs: {result}")
        if self.cpu.mem_read(0x201200, len(expected_payload)) != expected_payload:
            raise ValueError("original reply content disagrees with response sources")
        return {str(aid): int.from_bytes(self.cpu.mem_read(*RESPONSE[aid]), "little") for aid in aids}

    def run_case(self, speed_raw, throttle_raw, tach_raw, circumference, prior_speed,
                 warmup_enabled=False, curve_slot_zero=None):
        self.sample(dict(capture=2000, percent=50, clock_enabled=False))
        self.cpu.mem_write(TIRE, struct.pack("<I", circumference))
        self.cpu.mem_write(0x200BC3, bytes((prior_speed,)))
        self.cpu.mem_write(0x2005D4, b"\1")  # Take the alternate response source path.
        self.cpu.mem_write(0x200AC8, struct.pack("<I", 1000))
        self.cpu.mem_write(0x200ACC, bytes(4))
        if curve_slot_zero is not None:
            self.cpu.mem_write(0x2006CF, bytes((warmup_enabled,)))
            self.cpu.mem_write(0x200431, b"\0")
            self.cpu.mem_write(0x200598, bytes((curve_slot_zero,)))
        # Supply completed receive buffers in memory. The incoming speed
        # low byte is deliberately nonzero to distinguish whole-byte use.
        raw = bytes((0,)) + struct.pack("<HHHH", 1750, 0x2211, 1200, tach_raw)
        rpm_writes = self.run_parser(1, raw)
        speed = bytearray(14)
        pedal = bytearray(14)
        for image_offset, frame in ((0x78, speed), (0x6C, pedal)):
            source = INITIALIZED_SOURCE + A - SRAM_BASE + image_offset - IMAGE_BASE
            frame[1:5] = self.raw[source:source + 4]
            frame[5] = 8
        speed[7:9] = bytes((254, speed_raw))
        pedal[7:9] = bytes((throttle_raw, 65))
        speed_writes = self.run_parser(2, speed)
        pedal_writes = self.run_parser(2, pedal)
        speed_expected = expected(0x78, speed, 0, circumference)["0x13"]
        pedal_expected = min(4*throttle_raw//10, 100)
        expected_values = [speed_expected, pedal_expected, tach_raw//4]
        if [self.byte(SPEED), self.word(PEDAL), self.word(RPM)] != expected_values:
            raise ValueError(f"capture to SRAM mismatch for case {speed_raw}, {throttle_raw}, {tach_raw}")
        if not all(any(row["site"] == site for row in writes)
                   for site, writes in (("0x5ae6", rpm_writes), ("0x5b64", speed_writes), ("0x5b22", pedal_writes))):
            raise ValueError("could not witness each original producer")
        self.arg_trace = None
        self.previous_speed_reads.clear()
        self.global_writes.clear()
        self.cpu.reg_write(self.arm.UC_ARM_REG_LR, 0x3F00)
        result = self.call(0x50F0, [])
        if result["status"] != "returned" or self.arg_trace != [expected_values[2], speed_expected]:
            raise ValueError(f"scorer expected RPM/speed {[expected_values[2], speed_expected]}, "
                             f"saw {self.arg_trace} with control result {result}")
        if any(row["response"] != prior_speed for row in self.previous_speed_reads):
            raise ValueError("an early speed consumer did not see the retained response")
        a = self.readback()
        if a != {"5": pedal_expected, "8": speed_expected, "78": expected_values[2]}:
            raise ValueError("captured values differ from original AID readback")
        return {"captured_speed_high_byte": speed_raw, "pedal_byte": throttle_raw, "rpm_source_word": tach_raw,
                "circumference_f32_bits": hex(circumference), "prior_speed_response": prior_speed,
                "early_speed_reads": self.previous_speed_reads.copy(), "scorer_args": self.arg_trace,
                "readback": a}


def check_timing_writers(runner):
    rows = []
    for enabled, curve in ((False, 90), (True, 90), (True, 100)):
        runner.run_case(96, 0, 8000, COEFFICIENTS[0], 31, warmup_enabled=enabled, curve_slot_zero=curve)
        writes = [w for w in runner.global_writes if w["address"] == "0x200604"]
        sites = [w["site"] for w in writes]
        expected_sites = ["0x5278", "0x4cc2"] if enabled else ["0x5278"]
        scaled = 0x4CB4 in runner.visited
        final = int(writes[-1]["value"], 0) if writes else None
        if sites != expected_sites or scaled != (enabled and curve < 100) or final != (1200 if enabled else 1024):
            raise ValueError(f"timing writer check failed with warmup={enabled} and slot={curve}: {writes}, scaled={scaled}")
        rows.append({"warmup_enabled": enabled, "curve_slot_zero": curve, "curve_scaling_taken": scaled,
                     "timing_word_stores": writes, "final_word": final})
    return rows


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    runner = SignalRunner(raw)
    cases = [runner.run_case(speed, pedal, tach, coefficient, previous)
             for speed, pedal, tach in ((0, 0, 0), (1, 25, 3599), (48, 75, 4800),
                                       (50, 125, 6401), (96, 0, 8000), (160, 250, 12800))
             for coefficient in COEFFICIENTS for previous in (0, 31)]
    reads = {item["site"] for row in cases for item in row["early_speed_reads"]}
    if reads != {"0x529c", "0x549c"}:
        raise ValueError(f"missing an early retained-speed consumer: {reads}")
    return {"format": "quadzilla-capture-signal-readback-v1", "raw_sha256": SHA,
            "cases": cases, "case_count": len(cases), "unicorn": runner.uc.__version__,
            "timing_writer_cases": check_timing_writers(runner),
            "limits": ["Completed receive buffers and ready status supplied in emulated memory",
                       "Original parser, direct full control call and table-2 value reader, no function stubs",
                       "Runs compose those paths with copied capture state and explicit working settings",
                       "No CAN or app transport delivery, interrupt scheduling or physical-output measurement"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(1, f"Capture readback: {error}. Use the exact firmware with Unicorn 2.1.4.\n")
    summary = {"cases": report["case_count"], "timing_writer_cases": len(report["timing_writer_cases"]),
               "output": str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"{summary['cases']} capture/readback cases and {summary['timing_writer_cases']} timing writer cases. "
              f"Evidence: {args.output}")


if __name__ == "__main__":
    main()
