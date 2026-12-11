#!/usr/bin/env python3
"""Replay the startup wait using original TC2 callbacks through the IRQ wrapper."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_arm_exception_frames import DISPATCH, IRQ_EOI, VECTORS, WAIT, ExceptionReplay, SHA

WAIT_ACTIVE, WAIT_RESET, WAIT_EVENT, WAIT_COUNT = 0x200716, 0x200717, 0x200718, 0x200760
TC2_VECTOR = VECTORS + 4 * 14


def snapshot(replay):
    return {"active": replay.cpu.mem_read(WAIT_ACTIVE, 1)[0],
            "reset": replay.cpu.mem_read(WAIT_RESET, 1)[0],
            "event": replay.cpu.mem_read(WAIT_EVENT, 1)[0], "count": replay.word(WAIT_COUNT)}


def run_case(raw, injected):
    replay = ExceptionReplay(raw, stop_at_wait=True)
    initial = snapshot(replay)
    if initial != {"active": 1, "reset": 1, "event": 0, "count": 0}:
        raise ValueError("original reset initialized a different startup counter state")
    target = replay.word(TC2_VECTOR)
    if target != 0x6C95:
        raise ValueError(f"unexpected installed TC2 vector {target:#x}")
    saved_cpsr = replay.reg("CPSR")
    saved_registers = [replay.reg(name) for name in ("SP", "LR", *(f"R{n}" for n in range(13)))]
    bit = 1 << 14
    startup_commands = [w for w in replay.startup_aic_commands if int(w["value"], 0) & bit]
    if not startup_commands or startup_commands[-1]["address"] != "0xfffff120":
        raise ValueError("original startup did not enable source 14 through the recorded AIC commands")
    observed = []
    event_stores = []
    for number in range(1, injected + 1):
        replay.exception_writes.clear()
        replay.exception_reads.clear()
        replay.invoke_exception(True, target, saved_cpsr, WAIT)
        if replay.reg("PC") != WAIT or replay.reg("CPSR") != saved_cpsr:
            raise ValueError(f"callback {number} did not return to the original wait instruction")
        if [replay.reg(name) for name in ("SP", "LR", *(f"R{n}" for n in range(13)))] != saved_registers:
            raise ValueError(f"callback {number} did not restore the interrupted registers")
        stores = [w for w in replay.exception_writes if int(w["address"], 0) == WAIT_EVENT]
        event_stores.extend({"irq": number, **w} for w in stores)
        if [w["site"] for w in replay.exception_writes if int(w["address"], 0) == IRQ_EOI] != ["0x40cc"]:
            raise ValueError(f"callback {number} did not reach IRQ acknowledgement")
        if number in (1, 500, 501, 502, 503):
            observed.append({"irq": number, **snapshot(replay)})
    final = snapshot(replay)
    expected = {"active": int(injected < 502), "reset": int(injected == 0),
                "event": int(injected >= 502), "count": min(injected, 502)}
    if final != expected or [(e["irq"], e["site"], e["value"]) for e in event_stores] != (
        [(502, "0x6d3c", "0x1")] if injected >= 502 else []
    ):
        raise ValueError(f"callback threshold differs for {injected} supplied entries")
    replay.target = None
    # Let the original wait/branch and dispatcher selection run on their own.
    # At a budget stop below threshold, the PC must remain in the wait loop.
    replay.stop_at_wait = False
    replay.wait_releases = 1
    replay.cpu.emu_start(WAIT | 1, 0x3F00, count=3000)
    pc = replay.reg("PC")
    dispatched = pc == DISPATCH
    if dispatched != bool(final["event"]) or (not dispatched and not 0x7832 <= pc <= 0x783C):
        raise ValueError(f"unexpected startup wait outcome with {injected} supplied entries at {pc:#x}")
    return {"irq_entries": injected, "callback_pointer": hex(target), "first_wait_state": initial,
            "source14_startup_aic_commands": startup_commands,
            "selected_counter_samples": observed, "last_wait_state": final, "event_stores": event_stores,
            "stop_pc": hex(pc), "dispatcher_reached": dispatched,
            "initial_dispatcher_state": replay.cpu.mem_read(0x200790, 1)[0] if dispatched else None}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-tc2-startup-wait-v1", "raw_sha256": SHA,
            "cases": [run_case(raw, count) for count in (0, 501, 502, 503)],
            "limits": ["Original emulator reset starts at application vector 0x4000.",
                       "The host supplies each TC2 interrupt entry and the AIC's vector-register response.",
                       "Original IRQ wrapper, TC2 callback, exception return and foreground wait execute.",
                       "The startup-ready byte is written by the original callback only.",
                       "No actual IRQ cadence, arbitration, readiness delays or elapsed startup time are measured."]}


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
        parser.exit(1, f"TC2 startup replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    cases = report["cases"]
    summary = {"cases": len(cases), "first_release_irq": min(c["irq_entries"] for c in cases if c["dispatcher_reached"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Startup first released on IRQ {summary['first_release_irq']}. Evidence: {args.output}")


if __name__ == "__main__":
    main()
