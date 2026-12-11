#!/usr/bin/env python3
"""Check ADC-derived vehicle gauges through the original control and reply code."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_adc_pipeline import RINGS, table_value
from emulate_aid255_control_admission import AdmissionControlRunner
from emulate_integer_runtime import SHA

ADC = 0xFFFD8000
RESPONSE = {0: (0x200BBA, 1), 1: (0x200BBB, 1), 6: (0x200BC1, 1),
            75: (0x200BC6, 2), 76: (0x200BC8, 2)}
SAMPLES = {4: 400, 5: 640, 6: 768, 7: 422}


class SensorRunner(AdmissionControlRunner):
    def trace(self, cpu, address, size, user):
        super().trace(cpu, address, size, user)
        if address == 0x499C:
            self.backdown_input = self.word(0x2008A8)

    def readback(self):
        aids = sorted(RESPONSE)
        count_address, list_address, payload_address = (0x201100, 0x201000, 0x201200)
        self.cpu.mem_write(list_address, bytes(aids))
        self.cpu.mem_write(count_address, bytes((len(aids),)))
        self.cpu.reg_write(self.arm.UC_ARM_REG_LR, 0x3F00)
        result = self.call(0x7D80, [payload_address, 5, list_address, count_address])
        expected = b"".join(bytes((aid,)) + self.cpu.mem_read(*RESPONSE[aid]) for aid in aids)
        if (result != {"status": "returned", "r0": len(expected)} or self.byte(count_address)
                or self.cpu.mem_read(payload_address, len(expected)) != expected):
            raise ValueError(f"original reader did not publish the five selected AIDs: {result}")
        return {str(aid): int.from_bytes(self.cpu.mem_read(*RESPONSE[aid]), "little") for aid in aids}

    def run_case(self, channel3, offset, previous_page):
        # The established integration fixture seeds the rest of main control.
        self.sample(dict(capture=2000, percent=50, clock_enabled=False))
        page = int(channel3 >= 676)
        for address, value in ((0x200728, 0xFFFA0080), (0x2007E8, 0x2007F0), (0x200470, 249),
                               (0xFFFFF43C, 0x818), (0xFFFE0010, 0x30),
                               (ADC + 0x1C, 0xF8)):
            self.cpu.mem_write(address, struct.pack("<I", value))
        for address, value in ((0x2008A0, 0xF8), (0x200AFF, offset), (0x200AFE, previous_page),
                               (0x200AD2, 0), (0x200AFD, 0), (0x200792, 0),
                               (0x2005D8, 80), (0x2005DE, 0)):
            self.cpu.mem_write(address, bytes((value,)))
        for channel, sample in ((3, channel3), *SAMPLES.items()):
            self.cpu.mem_write(ADC + 0x30 + 4 * channel, struct.pack("<I", sample))
        self.cpu.mem_write(0x200721, b"\1" * 4)
        self.cpu.mem_write(0x200500, bytes(128))
        expected_adc = {}
        for channel, ring, output in RINGS:
            transformed = table_value(self.raw, channel, SAMPLES[channel], page, offset)
            self.cpu.mem_write(ring, struct.pack("<I", transformed) * 32)
            expected_adc[output] = transformed

        self.global_writes.clear()
        self.backdown_input = None
        self.invoke(0x76CC)
        adc = {address: self.word(address) for address in expected_adc}
        if adc != expected_adc or self.byte(0x200AFE) != page or self.backdown_input != adc[0x2008A8]:
            raise ValueError(f"ADC, page or backdown input changed for sample {channel3}, offset {offset}")
        oil = self.byte(0x2005D8)
        expected_readback = {"0": adc[0x2008B0], "1": self.byte(0x2005DB) + adc[0x2008A4],
                             "6": oil // 32 if page else oil, "75": adc[0x2008A8], "76": adc[0x2008AC]}
        readback = self.readback()
        if readback != expected_readback:
            raise ValueError(f"selected AID values changed for sample {channel3}, offset {offset}: {readback}")
        stores = [row for row in self.global_writes if row["address"] in
                  {hex(a + i) for a, width in RESPONSE.values() for i in range(width)}]
        return {"adc3_sample": channel3, "previous_page": previous_page, "selected_page": page, "adc4_offset": offset,
                "average_words": {hex(a): value for a, value in adc.items()}, "readback": readback,
                "backdown_first_input": self.backdown_input, "response_stores": stores}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    runner = SensorRunner(raw)
    cases = [runner.run_case(sample, offset, previous) for sample in (675, 676)
             for offset in (0, 20) for previous in (0, 1)]
    return {"format": "quadzilla-vehicle-sensor-sources-v1", "raw_sha256": SHA, "cases": cases,
            "channel_samples": {str(k): v for k, v in SAMPLES.items()},
            "limits": ["Original control cycle and response reader, no function substitutions",
                       "Supplied ADC samples, matching steady averaging history and initialized control fixture",
                       "No signal voltage, sensor calibration, board routing or live vehicle behavior measured"]}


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
        parser.exit(1, f"Vehicle sensor replay: {error}. Check the exact firmware and Unicorn 2.1.4.\n")
    count = len(report["cases"])
    summary = {"cases": count, "response_aids": sorted(RESPONSE), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"{count} original sensor/readback cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
