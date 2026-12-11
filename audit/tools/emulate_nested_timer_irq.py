#!/usr/bin/env python3
"""Replay a TC0 completion that preempts the original TC2 IRQ callback."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_arm_exception_frames import AIC, DISPATCH, IRQ_EOI, IRQ_SP, VECTORS, ExceptionReplay, SHA

ENABLE, DISABLE, MASK = AIC + 0x120, AIC + 0x124, AIC + 0x110
TRIGGER, COMPLETION, PERIODIC = 2, 12, 14
TRIGGER_BIT = 1 << TRIGGER
PAUSE_SITES = (0x6DA4, 0x6DB2)
REGISTERS = ("CPSR", "SP", "LR", *(f"R{n}" for n in range(13)))


class NestedTimerReplay(ExceptionReplay):
    def __init__(self, raw):
        self.active_replay = False
        super().__init__(raw)
        self.pending = set()
        self.levels = []
        self.acknowledged = []
        self.pause_at = None
        self.minimum_irq_sp = IRQ_SP
        self.initial_svc_sp = self.reg("SP")
        self.minimum_svc_sp = self.initial_svc_sp
        self.priorities = {source: self.word(AIC + 4 * source) & 7 for source in (2, 5, 6, 12, 13, 14)}
        if self.priorities != {2: 7, 5: 1, 6: 1, 12: 6, 13: 6, 14: 5}:
            raise ValueError("original AIC source priorities differ from the reviewed setup")
        mask = 0
        for command in self.startup_aic_commands:
            value = int(command["value"], 0)
            mask = mask | value if int(command["address"], 0) == ENABLE else mask & ~value
        if mask & sum(1 << source for source in (TRIGGER, COMPLETION, PERIODIC)) != 0x5004:
            raise ValueError("original setup did not enable the modeled timer and PIO sources")
        self.put(MASK, mask)
        self.put(0xFFFFF43C, 0x818)
        self.put(0x200788, 1, 1)
        self.active_replay = True

    def next_source(self):
        if self.reg("CPSR") & 0x80:
            return None
        priority = self.priorities[self.levels[-1]] if self.levels else -1
        eligible = [s for s in self.pending if self.word(MASK) & (1 << s) and self.priorities[s] > priority]
        return max(eligible, key=lambda s: (self.priorities[s], -s), default=None)

    def context(self):
        return tuple(self.reg(name) for name in REGISTERS)

    def state(self):
        return {"rearm_count": self.word(0x200770), "reset": self.cpu.mem_read(0x200726, 1)[0],
                "active": self.cpu.mem_read(0x200725, 1)[0], "ready": self.cpu.mem_read(0x200727, 1)[0],
                "pio_enabled": bool(self.word(MASK) & TRIGGER_BIT)}

    def code(self, cpu, address, size, user):
        if self.active_replay and self.levels:
            mode, sp = self.reg("CPSR") & 0x1F, self.reg("SP")
            if mode == 0x12:
                self.minimum_irq_sp = min(self.minimum_irq_sp, sp)
            if mode == 0x13:
                self.minimum_svc_sp = min(self.minimum_svc_sp, sp)
            if address == self.pause_at:
                cpu.emu_stop()
                return
        super().code(cpu, address, size, user)

    def write(self, cpu, access, address, size, value, user):
        super().write(cpu, access, address, size, value, user)
        if not self.active_replay:
            return
        if address == ENABLE:
            self.put(MASK, self.word(MASK) | value)
        if address == DISABLE:
            self.put(MASK, self.word(MASK) & ~value)
        if address == IRQ_EOI:
            self.acknowledged.append(self.levels.pop())

    def interrupt(self, source, resume):
        self.pending.add(source)
        if self.next_source() != source:
            raise ValueError(f"IRQ source {source} is not eligible in the priority fixture")
        self.pending.remove(source)
        self.levels.append(source)
        pointer = self.word(VECTORS + 4 * source)
        self.invoke_exception(True, pointer, self.reg("CPSR"), resume)


def run_case(raw, pause):
    replay = NestedTimerReplay(raw)
    original = replay.context()
    replay.interrupt(TRIGGER, DISPATCH)
    if replay.context() != original or replay.levels or replay.state()["pio_enabled"]:
        raise ValueError("original PA30 trigger callback did not return and mask its source")
    replay.acknowledged.clear()
    replay.minimum_irq_sp = IRQ_SP
    replay.minimum_svc_sp = replay.initial_svc_sp
    replay.pause_at = pause
    replay.interrupt(PERIODIC, DISPATCH)
    if replay.reg("PC") != pause or replay.levels != [PERIODIC]:
        raise ValueError("could not pause the original TC2 callback at the selected instruction")
    paused = replay.context()

    # A pending repeat, lower priorities and the masked PIO source wait.
    deferred = {TRIGGER, 5, 6, PERIODIC}
    replay.pending.update(deferred)
    if replay.next_source() is not None:
        raise ValueError("modeled AIC admitted a masked, equal or lower priority source")
    replay.pause_at = None
    replay.interrupt(COMPLETION, pause)
    if (replay.reg("PC"), replay.context(), replay.levels, replay.acknowledged) != (pause, paused, [PERIODIC], [COMPLETION]):
        raise ValueError("nested original TC0 callback did not restore the interrupted TC2 state")
    nested_state = replay.state()

    replay.target = replay.word(VECTORS + 4 * PERIODIC)
    replay.resume_pc = DISPATCH
    replay.cpu.emu_start(pause | 1, DISPATCH, count=4096)
    if replay.context() != original or replay.levels or replay.acknowledged != [COMPLETION, PERIODIC]:
        raise ValueError("original outer TC2 callback did not finish after the nested return")
    outer_state = replay.state()
    if replay.next_source() != PERIODIC:
        raise ValueError("a pending equal-priority event must wait for the outer acknowledgement")
    # End the priority comparison before supplying the counted TC2 events.
    replay.pending.clear()
    depth = {"irq": IRQ_SP - replay.minimum_irq_sp, "supervisor": replay.initial_svc_sp - replay.minimum_svc_sp}
    earlier = pause == PAUSE_SITES[0]
    if (nested_state["reset"], nested_state["active"], outer_state["reset"], outer_state["rearm_count"], depth) != (
        1, 1, int(not earlier), int(earlier), {"irq": 24, "supervisor": 60}
    ):
        raise ValueError("nested callback did not produce the expected original-frame and counter effects")

    reenabled = []
    for number in range(1, 8):
        replay.interrupt(PERIODIC, DISPATCH)
        if replay.context() != original or replay.levels:
            raise ValueError(f"ordinary TC2 IRQ {number} lost the foreground frame")
        state = replay.state()
        if state["pio_enabled"]:
            reenabled.append(number)
    first_reenable = min(reenabled, default=None)
    if first_reenable != (6 if earlier else 7) or not replay.state()["ready"]:
        raise ValueError("PIO re-enable did not follow the predicted count boundary")
    return {"tc2_interrupted_at": hex(pause), "nested_irq_order": [PERIODIC, COMPLETION],
            "deferred_sources_at_nesting_point": sorted(deferred),
            "nested_acknowledgement_order": replay.acknowledged[:2], "stack_depth_below_foreground": depth,
            "after_inner_return": nested_state, "after_outer_return": outer_state,
            "first_following_tc2_irq_to_reenable_pio": first_reenable}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-nested-timer-irq-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, site) for site in PAUSE_SITES],
            "limits": ["The host supplies the normal-mode AIC priority decision, vector response and IRQ entry state.",
                       "The original ARM wrappers, banked frames, PIO, TC0 and TC2 bodies execute.",
                       "The host supplies PA30 and TC0 compare events and their order; PIO mask writes update a synthetic AIC mask.",
                       "Stack measurements cover these two schedules. Hardware IRQ latency, other nesting and external waveforms are unmeasured."]}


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
        parser.exit(1, f"Nested timer replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    indices = [case["first_following_tc2_irq_to_reenable_pio"] for case in report["cases"]]
    summary = {"cases": len(indices), "following_tc2_irq_at_reenable": indices, "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked two nested IRQ schedules. Evidence: {args.output}")


if __name__ == "__main__":
    main()
