#!/usr/bin/env python3
"""Trace ordinary EGT cooldown from an iQuad setting to GPIO commands."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

from emulate_adc_pipeline import table_value
from emulate_arm_exception_frames import DISPATCH, VECTORS, ExceptionReplay, SHA

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from x2com_crc import add_crc

PIO_STATUS, PIO_SET, PIO_CLEAR = 0xFFFFF43C, 0xFFFFF430, 0xFFFFF434
ADC_STATUS, ADC_RESULTS = 0xFFFD801C, 0xFFFD803C
PA24, PA28 = 1 << 24, 1 << 28
RXB0, SPI_RPR, SPI_RCR = 0x2005C4, 0xFFFE0100, 0xFFFE0104
EGT_RING, EGT_AVERAGE = 0x200934, 0x2008A8
TEMP_TARGET, TEMP_OFFSET = 351, 0x200AFF
SHORT_ACTIVE, SHORT_RESET, SHORT_EXPIRED, SHORT_COUNT = 0x200AD9, 0x200ADA, 0x200ADB, 0x20077C


class CooldownReplay(ExceptionReplay):
    def __init__(self, raw):
        self.running = False
        super().__init__(raw)
        self.raw = raw
        self.started = False
        self.commands = []
        self.receive = []
        self.admission = []
        self.adc_passes = 0

    def byte(self, address):
        return self.cpu.mem_read(address, 1)[0]

    def code(self, cpu, address, size, user):
        if not self.running or self.target is not None:
            return super().code(cpu, address, size, user)
        if address == DISPATCH:
            if self.started:
                cpu.emu_stop()
            self.started = True
        if address == 0x6028:
            self.admission.append(self.reg("R0"))
        if address == 0x4214:
            self.adc_passes += 1

    def write(self, cpu, access, address, size, value, user):
        if not self.running or self.target is not None:
            return super().write(cpu, access, address, size, value, user)
        if address in (PIO_SET, PIO_CLEAR) and value == PA24:
            self.commands.append({"site": hex(self.reg("PC")), "command": "set" if address == PIO_SET else "clear"})
        if address == SPI_RCR:
            self.receive.append((self.word(SPI_RPR), value))

    def snapshot(self):
        return {"main_state": self.byte(0x200790), "egt_average": self.word(EGT_AVERAGE),
                "short_active": self.byte(SHORT_ACTIVE), "short_reset": self.byte(SHORT_RESET),
                "short_expired": self.byte(SHORT_EXPIRED), "short_count": self.word(SHORT_COUNT),
                "long_limit": self.word(0x20072C)}

    def foreground(self, name, pins, ad4=None):
        self.put(PIO_STATUS, pins)
        self.put(ADC_STATUS, 0xF8 if ad4 is not None else 0)
        if ad4 is not None:
            for i, value in enumerate((670, ad4, 640, 200, 400)):
                self.put(ADC_RESULTS + i * 4, value)
        self.running = True
        self.started = False
        self.commands.clear()
        self.receive.clear()
        self.admission.clear()
        self.adc_passes = 0
        before = self.snapshot()
        sp = self.reg("SP")
        self.cpu.emu_start(DISPATCH | 1, 0x3F00, count=20000)
        if (self.reg("PC"), self.reg("SP")) != (DISPATCH, sp):
            raise ValueError(f"{name} did not return to the dispatcher")
        return {"step": name, "pio_status": hex(pins), "ready_ad4_code": ad4,
                "before": before, "after": self.snapshot(), "adc_passes": self.adc_passes,
                "pa24_commands": self.commands.copy()}

    def callbacks(self, name, count):
        saved = self.reg("CPSR")
        target = self.word(VECTORS + 4 * 14)
        expiry_stores = []
        for index in range(1, count + 1):
            self.exception_writes.clear()
            self.invoke_exception(True, target, saved, DISPATCH)
            if (self.reg("PC"), self.reg("CPSR")) != (DISPATCH, saved):
                raise ValueError(f"{name} IRQ {index} did not return to the dispatcher")
            expiry_stores.extend({"callback": index, "site": w["site"], "value": w["value"]}
                                 for w in self.exception_writes if int(w["address"], 0) == SHORT_EXPIRED)
        self.target = None
        return {"step": name, "callbacks": count, "after": self.snapshot(), "expiry_stores": expiry_stores}


def run_case(raw, warm_sample_before_expiry):
    replay = CooldownReplay(raw)
    ready, receiving = 0x81C, 0x814
    key_off = ready | PA28
    frame = add_crc(bytes((0x15, 152, 1)) + struct.pack("<H", TEMP_TARGET))
    replay.cpu.mem_write(replay.word(0x2007E8), frame)
    replay.put(0x200AFD, 1, 1)
    replay.foreground("receive_egt_setting_and_arm_rxb0", receiving)
    if replay.admission != [1] or replay.receive != [(RXB0, 9)]:
        raise ValueError(f"expected original setting admission and RXB0 descriptor, got {replay.admission, replay.receive}")
    if (replay.byte(0x2006DF), replay.byte(0x2006DE), replay.word(0x2006E0) & 0xFFFF) != (1, 0, TEMP_TARGET):
        raise ValueError("AID 152 did not enable EGT mode with the expected target")

    # The initial ring represents steady running before the key-off comparison.
    # The original ADC foreground code produces and updates the averaged word.
    offset = replay.byte(TEMP_OFFSET)
    hot, cold, hot_again = [table_value(raw, 4, code, 0, offset) for code in (127, 0, 258)]
    if (hot, cold, hot_again) != (362, 32, 700):
        raise ValueError("unexpected initial EGT lookup or offset")
    replay.cpu.mem_write(EGT_RING, struct.pack("<32I", *([hot] * 32)))
    replay.callbacks("arm_adc_averaging", 33)
    receive = b"\0" + struct.pack("<4H", 1800, 0, 1500, 3200)
    replay.cpu.mem_write(RXB0, receive)
    initial = replay.foreground("capture_rpm_and_steady_egt", receiving, 127)
    if replay.word(0x2005EC) != 800 or initial["after"]["egt_average"] != hot:
        raise ValueError("ordinary RPM capture or initial EGT average differs")

    steps = [initial, replay.foreground("key_off_enters_cooldown", key_off)]
    if steps[-1]["after"]["main_state"] != 2 or steps[-1]["after"]["long_limit"] != 6000000:
        raise ValueError("PA28 key-off fixture did not enter EGT cooldown")
    replay.callbacks("rearm_adc_and_long_counter", 1)
    steps.append(replay.foreground("cold_sample_still_uses_earlier_hot_average", key_off, 0))
    first_cold = (hot * 31 + cold) // 32
    if first_cold != TEMP_TARGET or steps[-1]["after"]["egt_average"] != first_cold or steps[-1]["after"]["short_active"]:
        raise ValueError("the new ADC sample did not reach the target after the hot decision")
    steps.append(replay.foreground("target_equality_starts_short_counter", key_off))
    if (steps[-1]["after"]["short_active"], steps[-1]["after"]["short_reset"]) != (1, 1):
        raise ValueError("the next iteration did not arm the short EGT counter at equality")

    steps.append(replay.callbacks("short_counter_one_before_expiry", 4001))
    if (steps[-1]["after"]["short_count"], steps[-1]["after"]["short_expired"]) != (4001, 0):
        raise ValueError("short timer expired earlier than the prior-count check")
    steps.append(replay.foreground("one_iteration_before_expiry", key_off, 258 if warm_sample_before_expiry else None))
    if steps[-1]["after"]["main_state"] != 2:
        raise ValueError("state 2 exited before short expiry")
    steps.append(replay.callbacks("short_expiry_callback", 1))
    if steps[-1]["expiry_stores"] != [{"callback": 1, "site": "0x6e34", "value": "0x1"}]:
        raise ValueError("expected the original callback to write the short expiry at count 4002")

    result = replay.foreground("dispatcher_after_expiry", key_off, None if warm_sample_before_expiry else 258)
    steps.append(result)
    reheated = (30 * hot + cold + hot_again) // 32
    expected = (reheated, 2, 1, ["set"]) if warm_sample_before_expiry else (TEMP_TARGET, 3, 0, ["set", "clear"])
    if (result["before"]["egt_average"], result["after"]["main_state"], result["adc_passes"],
        [row["command"] for row in result["pa24_commands"]]) != expected or (
            warm_sample_before_expiry and (result["after"]["short_expired"], result["after"]["short_active"]) != (0, 0)):
        raise ValueError(f"unexpected PA24 decision with earlier warm sample = {warm_sample_before_expiry}: {result}")
    return {"warm_sample_processed_before_expiry": warm_sample_before_expiry,
            "iQuad_frame": frame.hex(), "rxb0_record": receive.hex(), "rxb0_rpm": 800, "steps": steps}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-egt-cooldown-v1", "raw_sha256": SHA, "target": TEMP_TARGET,
            "cases": [run_case(raw, earlier) for earlier in (False, True)],
            "limits": ["The original reset runs with supplied readiness, including the startup wait release.",
                       "Ordinary completed iQuad and MCP2515 receive data are supplied in memory.",
                       "The AD4 ring starts with a controlled steady sample history. ADC results and interrupt arrivals are supplied.",
                       "Callback groups run without foreground iteration except at the listed steps.",
                       "PA24 register commands establish software intent. Pin levels, elapsed time and truck response are unmeasured."]}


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
        parser.exit(1, f"EGT cooldown replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    states = [case["steps"][-1]["after"]["main_state"] for case in report["cases"]]
    print(json.dumps({"cases": 2, "final_states": states, "output": str(args.output)}) if args.json else
          f"Checked two EGT cooldown schedules, final states {states}. Evidence: {args.output}")


if __name__ == "__main__":
    main()
