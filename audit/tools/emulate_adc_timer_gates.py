#!/usr/bin/env python3
"""Connect TC2 software flags to ADC averaging in original control cycles."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_adc_pipeline import RINGS, table_value
from emulate_arm_exception_frames import DISPATCH, VECTORS, ExceptionReplay, SHA

ADC, GATE_BASE, STATUS = 0xFFFD8000, 0x200721, 0x2008A0
ACTIVE, RESET, COUNTER = 0x20071F, 0x200720, 0x200768
SAMPLES = {3: 670, 4: 500, 5: 640, 6: 200, 7: 400}
OUTPUT_STORES = {4: "0x425e", 5: "0x4288", 6: "0x42b4", 7: "0x42e0"}


def gates(replay):
    return list(replay.cpu.mem_read(GATE_BASE, 4))


def state(replay):
    return {"callback_counter": replay.word(COUNTER),
            "active": replay.cpu.mem_read(ACTIVE, 1)[0], "reset": replay.cpu.mem_read(RESET, 1)[0],
            "gates": gates(replay), "pending_channel_mask": replay.cpu.mem_read(STATUS, 1)[0],
            "averages_ad4_through_ad7": [replay.word(output) for _, _, output in RINGS]}


def interrupts(replay, count):
    saved_cpsr = replay.reg("CPSR")
    pointer = replay.word(VECTORS + 4 * 14)
    for number in range(1, count + 1):
        replay.exception_writes.clear()
        replay.invoke_exception(True, pointer, saved_cpsr, DISPATCH)
        if replay.reg("PC") != DISPATCH or replay.reg("CPSR") != saved_cpsr:
            raise ValueError(f"ADC-gate TC2 callback {number} did not return")
        if number == count:
            stores = [w for w in replay.exception_writes if GATE_BASE <= int(w["address"], 0) < GATE_BASE + 4]
            return {"site": "0x6c94", "callback_number_in_step": number,
                    "gate_stores": stores, **state(replay)}


def foreground(raw, replay, mask):
    before = state(replay)
    replay.exception_writes.clear()
    replay.put(ADC + 0x1C, mask)
    for channel, sample in SAMPLES.items():
        replay.put(ADC + 0x30 + 4 * channel, sample)
    # Independently predict each ring and average using its pre-call contents.
    rings = {}
    for channel, ring, output in RINGS:
        original = list(struct.unpack("<32I", replay.cpu.mem_read(ring, 128)))
        enabled = bool(before["gates"][channel - 4] and mask & (1 << channel))
        should_be = original
        expected_average = replay.word(output)
        if enabled:
            page = 0 if mask & 8 else replay.cpu.mem_read(0x200AFE, 1)[0]
            offset = replay.cpu.mem_read(0x200AFF, 1)[0]
            sample = table_value(raw, channel, SAMPLES[channel], page, offset) & 0xFFFFFFFF
            should_be = original[1:] + [sample]
            expected_average = (sum(should_be) & 0xFFFFFFFF) >> 5
        rings[channel] = (should_be, expected_average, enabled)
    sp = replay.reg("SP")
    replay.set_reg("LR", 0x3F00)
    replay.cpu.emu_start(0x76CD, 0x3F00, count=16000)
    if replay.reg("PC") != 0x3F00 or replay.reg("SP") != sp:
        raise ValueError("original ADC/control cycle did not return")
    expected_writers = [OUTPUT_STORES[channel] for channel in rings if rings[channel][2]]
    average_stores = [w for w in replay.exception_writes if w["site"] in OUTPUT_STORES.values()]
    if [w["site"] for w in average_stores] != expected_writers:
        raise ValueError("average writers differ from the supplied ADC gate/start state")
    for channel, ring, output in RINGS:
        values, average, _ = rings[channel]
        if replay.cpu.mem_read(ring, 128) != struct.pack("<32I", *values) or replay.word(output) != average:
            raise ValueError(f"ADC sample ring or mean differs for channel {channel}")
    pending = before["pending_channel_mask"] & ~mask
    after = state(replay)
    command = [w for w in replay.exception_writes if int(w["address"], 0) == ADC]
    if (after["pending_channel_mask"], len(command)) != (pending if pending else 0xF8, int(pending == 0)):
        raise ValueError("next conversion request did not follow the pending-channel byte")
    if after["gates"] != [int(gate and not mask & (1 << channel))
                          for channel, gate in zip(range(4, 8), before["gates"], strict=True)]:
        raise ValueError("a channel consumed the wrong TC2 gate")
    return {"supplied_adc_status": hex(mask), "before": before, "after": after,
            "average_writes": average_stores, "adc_start_writes": command}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    replay = ExceptionReplay(raw)
    initial = state(replay)
    if initial["gates"] != [0]*4 or (initial["active"], initial["reset"], initial["callback_counter"]) != (1, 1, 0):
        raise ValueError("the ADC initializer no longer has the same timer contract")
    before_threshold = interrupts(replay, 32)
    first_cycle = foreground(raw, replay, 0xF8)
    threshold = interrupts(replay, 1)
    one_update = foreground(raw, replay, 0xF8)
    already_used = foreground(raw, replay, 0xF8)
    next_tick = interrupts(replay, 1)
    partial4 = foreground(raw, replay, 0x10)
    partial_rest = foreground(raw, replay, 0xE8)
    if ([p["callback_counter"] for p in (before_threshold, threshold, next_tick)] != [32, 33, 34]
        or [p["gates"] for p in (before_threshold, threshold, next_tick)] != [[0]*4, [1]*4, [1]*4]):
        raise ValueError("original ADC software gate timing differs")
    return {"format": "quadzilla-adc-timer-gates-v1", "raw_sha256": SHA,
            "supplied_adc_codes": {str(channel): code for channel, code in SAMPLES.items()},
            "state_after_startup": initial,
            "callback_steps": [before_threshold, threshold, next_tick],
            "foreground_cycles": [first_cycle, one_update, already_used, partial4, partial_rest],
            "limits": ["Original ADC initialization and complete control cycles execute, with supplied ADC ready bits and samples.",
                       "The harness supplies TC2 exception entry and the AIC vector value. It does not set ADC averaging gates.",
                       "No physical ADC sampling cadence, waveform, input voltage, IRQ nesting or concurrent producer is modeled."]}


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
        parser.exit(1, f"ADC timer-gate replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cycle_cases": len(report["foreground_cycles"]), "first_gate_arm_callback": 33, "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked five original ADC/control cycles. Evidence: {args.output}")


if __name__ == "__main__":
    main()
