#!/usr/bin/env python3
"""Trace the GPIO, TC0 and TC2 callbacks that rearm the pump-trigger input."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_arm_exception_frames import AIC, DISPATCH, IRQ_EOI, VECTORS, ExceptionReplay, SHA

STATES = {"active": 0x200725, "reset": 0x200726, "ready": 0x200727,
          "age_reset": 0x200ADC, "age_elapsed": 0x200ADD}
MASK, ENABLE, DISABLE = AIC + 0x110, AIC + 0x120, AIC + 0x124
TRIGGER = 1 << 2
TIMER_COMMANDS = (0xFFFA0000, 0xFFFA0040)


def run(raw, complete_tc0):
    import unicorn

    replay = ExceptionReplay(raw)
    # A configured control/interrupt boundary. Actual timer status changes and
    # event delivery are supplied, while the original exception bodies execute.
    for address, value, width in ((0x200788, 1, 1), (0x200789, 1, 1), (0xFFFFF43C, 0x818, 4),
                                  (0xFFFA0020, 0x10, 4), (0xFFFA0060, 0x10, 4),
                                  (0xFFFA00A0, 0x10, 4), (MASK, TRIGGER, 4)):
        replay.put(address, value, width)

    def model_mask(cpu, access, address, size, value, user):
        if address == DISABLE:
            replay.put(MASK, replay.word(MASK) & ~value)
        if address == ENABLE:
            replay.put(MASK, replay.word(MASK) | value)

    replay.cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, model_mask, begin=ENABLE, end=DISABLE)
    saved = replay.reg("CPSR")
    regs = ("SP", "LR", *(f"R{n}" for n in range(13)))
    retained = [replay.reg(n) for n in regs]
    trace = []

    def interrupt(slot, number, include):
        replay.exception_writes.clear()
        replay.exception_reads.clear()
        replay.invoke_exception(True, replay.word(VECTORS + 4 * slot), saved, DISPATCH)
        if (replay.reg("PC"), replay.reg("CPSR"), [replay.reg(n) for n in regs]) != (DISPATCH, saved, retained):
            raise ValueError(f"source {slot} did not return to the dispatcher with its frame")
        if [w["site"] for w in replay.exception_writes if int(w["address"], 0) == IRQ_EOI] != ["0x40cc"]:
            raise ValueError(f"source {slot} did not execute IRQ acknowledgement")
        watched = [w for w in replay.exception_writes if int(w["address"], 0) in
                   (*TIMER_COMMANDS, ENABLE, DISABLE, AIC + 0x128, *STATES.values())]
        if include:
            state = {name: replay.cpu.mem_read(address, 1)[0] for name, address in STATES.items()}
            trace.append({"source": slot, "tc2_index": number, "trigger_enabled": bool(replay.word(MASK) & TRIGGER),
                          "rearm_count": replay.word(0x200770), "age_count": replay.word(0x200780),
                          "flags": state, "stores": watched})
        return watched

    gpio = interrupt(2, None, True)
    if ([row["site"] for row in gpio] != ["0x746c", "0x7470", "0x7476", "0x747a"]
        or replay.word(MASK) & TRIGGER):
        raise ValueError("PA30 fixture did not start the two counters and mask its trigger")
    if complete_tc0:
        done = interrupt(12, None, True)
        if [row["site"] for row in done] != ["0x6c4e", "0x6c54", "0x6c58", "0x6c5a"]:
            raise ValueError("TC0 completion did not arm its reset-and-active flags")
    enable_callbacks = []
    age_first = None
    count = 1008 if complete_tc0 else 8
    for number in range(1, count + 1):
        watched = interrupt(14, number, number in (1, 6, 7, 8, 1007, 1008))
        if any(int(w["address"], 0) == ENABLE and int(w["value"], 0) & TRIGGER for w in watched):
            enable_callbacks.append(number)
        if age_first is None and any(w["site"] == "0x6e4c" and w["value"] == "0x1" for w in watched):
            age_first = number
    if enable_callbacks != ([7] if complete_tc0 else []) or age_first != (1008 if complete_tc0 else None):
        raise ValueError("trigger rearm did not follow the expected TC0 and TC2 boundaries")
    return {"tc0_completion_supplied": complete_tc0, "rearm_callback_numbers": enable_callbacks,
            "first_age_elapsed_callback_after_tc0": age_first, "sampled_callbacks": trace}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-pump-trigger-rearm-v1", "raw_sha256": SHA,
            "cases": [run(raw, complete) for complete in (False, True)],
            "limits": ["The host supplies an eligible PA30 interrupt, timer flags and the selected IRQ entries.",
                       "AIC enable and disable commands update only their corresponding bits in a synthetic mask.",
                       "The original vector wrapper and three original callback bodies execute.",
                       "Foreground output-ready flags and later control interleavings remain controlled or outside these cases.",
                       "No electrical trigger, timer clock, live interrupt latency or pump output is measured."]}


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
        parser.exit(1, f"Pump-trigger replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "rearm": report["cases"][1]["rearm_callback_numbers"],
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked two input-rearm cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
