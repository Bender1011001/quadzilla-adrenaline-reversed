#!/usr/bin/env python3
"""Replay a TC2-driven SPI timeout during original key-state reinitialization."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_arm_exception_frames import AIC, DISPATCH, IRQ_EOI, IRQ_VECTOR, SHA, VECTORS
from emulate_nested_timer_irq import ENABLE, MASK, NestedTimerReplay, PERIODIC

GPIO_STATUS, SPI_STATUS, RESET_COMMAND = 0xFFFFF43C, 0xFFFE0010, 0xFFFFFD00
PINS_READY, PA28 = 0x81C, 1 << 28
WAIT, ACTIVE, RESET, EXPIRED, COUNTER = 0x5798, 0x200AD3, 0x200AD4, 0x200AD5, 0x200774
CASE_CALLS = (0x78C0, 0x74E8, 0x6FB4, 0x6BD8, 0x575C, 0x4330, 0x725C, 0x800C, 0x78C4)


class ReinitTimeoutReplay(NestedTimerReplay):
    def __init__(self, raw):
        self.foreground = False
        self.stop_site = None
        self.dispatches = 0
        self.calls = []
        self.aic_writes = []
        self.reset_commands = []
        super().__init__(raw)

    def byte(self, address):
        return self.cpu.mem_read(address, 1)[0]

    def timer_state(self):
        return {"active": self.byte(ACTIVE), "reset": self.byte(RESET), "expired": self.byte(EXPIRED), "count": self.word(COUNTER)}

    def code(self, cpu, address, size, user):
        if self.foreground and self.target is None:
            if address in CASE_CALLS:
                self.calls.append(hex(address))
            if address == DISPATCH:
                self.dispatches += 1
            if address == self.stop_site or self.dispatches == 2:
                cpu.emu_stop()
            return
        super().code(cpu, address, size, user)

    def write(self, cpu, access, address, size, value, user):
        if self.foreground and self.target is None:
            if AIC <= address < AIC + 0x138:
                self.aic_writes.append({"site": hex(self.reg("PC")), "address": hex(address), "value": hex(value)})
            if address == RESET_COMMAND:
                self.reset_commands.append({"site": hex(self.reg("PC")), "address": hex(address), "value": hex(value)})
                cpu.emu_stop()
        super().write(cpu, access, address, size, value, user)

    def run_foreground(self, entry=DISPATCH, stop_site=None, budget=20000):
        self.foreground = True
        self.dispatches = 1 if entry != DISPATCH else 0
        self.stop_site = stop_site
        self.cpu.emu_start(entry | 1, 0x3F00, count=budget)
        self.foreground = False
        return self.reg("PC")

    def timer_events(self, count):
        original = self.context()
        samples, stores = [], []
        for number in range(1, count + 1):
            self.exception_writes.clear()
            self.exception_reads.clear()
            self.acknowledged.clear()
            self.interrupt(PERIODIC, WAIT)
            if self.reg("PC") != WAIT or self.context() != original or self.levels or self.acknowledged != [PERIODIC]:
                raise ValueError(f"original TC2 IRQ {number} did not restore the foreground frame")
            if self.exception_reads != [{"site": "0x40a8", "address": hex(IRQ_VECTOR), "value": "0x6c95"}]:
                raise ValueError(f"original TC2 IRQ {number} did not read the installed callback")
            if [w["site"] for w in self.exception_writes if int(w["address"], 0) == IRQ_EOI] != ["0x40cc"]:
                raise ValueError(f"original TC2 IRQ {number} did not write the interrupt acknowledgement")
            stores.extend({"irq": number, **w} for w in self.exception_writes if int(w["address"], 0) == EXPIRED)
            if number in (1, 3001, 3002):
                samples.append({"irq": number, **self.timer_state()})
        self.target = None
        return samples, stores


def run_case(raw, ready, events):
    replay = ReinitTimeoutReplay(raw)
    replay.put(GPIO_STATUS, PINS_READY | PA28)
    if replay.run_foreground() != DISPATCH or replay.byte(0x200790) != 0:
        raise ValueError("original PA28-high path did not enter state 0")
    replay.aic_writes.clear()
    replay.put(GPIO_STATUS, PINS_READY)
    replay.put(SPI_STATUS, 0x30 if ready else 0)
    pc = replay.run_foreground(stop_site=None if ready else WAIT)
    paused = replay.timer_state()
    initial_mask = replay.word(MASK)
    pointer = replay.word(VECTORS + 4 * PERIODIC)
    samples, expiry_stores = [], []
    if ready:
        if (pc, replay.byte(0x200790), initial_mask) != (DISPATCH, 1, 0x7064):
            raise ValueError("ready state-0 setup did not return with all six sources enabled")
    else:
        if (pc, initial_mask, pointer, paused) != (WAIT, 0x7024, 0x6C95, {"active": 1, "reset": 1, "expired": 0, "count": 0}):
            raise ValueError("unready state-0 setup did not stop at the armed SPI poll")
        if not any(w == {"site": "0x7098", "address": hex(ENABLE), "value": "0x4000"} for w in replay.aic_writes):
            raise ValueError("original reinitializer did not enable TC2 before SPI polling")
        samples, expiry_stores = replay.timer_events(events)
        pc = replay.run_foreground(WAIT)
    expected_reset = events == 3002
    if expected_reset:
        expected_store = {"irq": 3002, "site": "0x6df4", "address": hex(EXPIRED), "size": 1, "value": "0x1", "mode_control": "0x33"}
        if pc != 0x59B0 or expiry_stores != [expected_store] or replay.reset_commands != [
            {"site": "0x59b0", "address": hex(RESET_COMMAND), "value": "0xa500000d"}
        ]:
            raise ValueError("original TC2 expiry did not cause the expected reset request")
    elif expiry_stores or replay.reset_commands or (not ready and not 0x5788 <= pc <= 0x579C and not 0x6B48 <= pc < 0x6B98):
        raise ValueError("SPI wait made unexpected progress before TC2 expiry")
    expected_calls = [hex(a) for a in (CASE_CALLS if ready else CASE_CALLS[:5])]
    if replay.calls != expected_calls or replay.word(MASK) != initial_mask:
        raise ValueError("peripheral setup reached unexpected callees or enabled additional sources")
    return {"spi_ready": ready, "supplied_tc2_events": events, "calls": replay.calls, "callback_pointer": hex(pointer),
            "state_at_first_stop": paused, "event_samples": samples, "expiry_stores": expiry_stores,
            "aic_foreground_writes": replay.aic_writes, "mask_after_setup_or_at_wait": hex(initial_mask),
            "reset_requests": replay.reset_commands, "final_pc": hex(pc), "final_main_state": replay.byte(0x200790)}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-spi-reinit-timeout-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, ready, events) for ready, events in ((True, 0), (False, 0), (False, 3001), (False, 3002))],
            "limits": ["Original reset and PA28 dispatcher paths execute with supplied pin and readiness values.",
                       "TC2 entries are supplied at a paused polling instruction with the mask maintained from the original AIC commands.",
                       "The original IRQ wrapper, callback and foreground timeout checks run without a host write to the timeout flag.",
                       "The emulator stops at the reset request. Reset acceptance, electrical behavior and elapsed time are unmeasured."]}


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
        parser.exit(1, f"SPI reinitialization replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    timeout = next(c for c in report["cases"] if c["reset_requests"])
    summary = {"cases": len(report["cases"]), "first_reset_at_irq_count": timeout["supplied_tc2_events"], "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Replayed four setup paths. Reset request at IRQ 3002. Evidence: {args.output}")


if __name__ == "__main__":
    main()
