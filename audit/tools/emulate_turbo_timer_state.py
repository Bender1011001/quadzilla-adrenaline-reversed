#!/usr/bin/env python3
"""Trace ordinary turbo-timer entry, GPIO commands and exit without hardware."""
import argparse
import hashlib
import json
from pathlib import Path

from emulate_integer_runtime import SHA
from emulate_main_loop_dispatch import MainLoopRunner
from emulate_tc2_callback import CallbackRunner

PA28_HIGH = 1 << 28
PA24_MASK = hex(1 << 24)
PIO_SODR = "0xfffff430"
PIO_CODR = "0xfffff434"


def fields(address, value, width=1):
    return tuple((address + i, byte) for i, byte in enumerate(value.to_bytes(width, "little")))


def snapshot(runner):
    return {name: int.from_bytes(runner.cpu.mem_read(address, width), "little")
            for name, address, width in (("main_state", 0x200790, 1), ("expiry", 0x200715, 1),
                                         ("timer_active", 0x200713, 1), ("counter_limit", 0x20072C, 4),
                                         ("egt_target", 0x200794, 2), ("cold_timer_reset", 0x200AD9, 1),
                                         ("cold_timer_expiry", 0x200ADB, 1))}


def dispatch(runner, name, state, flags, expected_state, pin_status=PA28_HIGH):
    result = runner.sample(name, state, pin_status, flags)
    actual = snapshot(runner)
    if actual["main_state"] != expected_state:
        raise ValueError(f"{name}: expected state {expected_state}, got {actual}")
    commands = [row for row in result["writes"] if row["address"] in (PIO_SODR, PIO_CODR)]
    pa24 = [row["address"] for row in commands if row["value"] == PA24_MASK]
    expected_commands = {1: [PIO_CODR], 2: [PIO_SODR] + ([PIO_CODR] if expected_state == 3 else [])}
    if pa24 != expected_commands[state]:
        raise ValueError(f"{name}: unexpected PA24 sequence {pa24}")
    return {"case": name, "initial_state": state, **actual, "stop": result["stop_reason"],
            "gpio_commands": commands}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    runner = MainLoopRunner(raw)
    timer = CallbackRunner(raw)
    timed = ((0x2006DF, 1), (0x2006DE, 1), *fields(0x2006E0, 10, 2))
    hot = ((0x2006DF, 1), (0x2006DE, 0), *fields(0x2006E0, 350, 2), *fields(0x2008A8, 351, 4))
    rpm = fields(0x2005EC, 800, 4)
    special = ((0x200791, 1), (0x2005DD, 1))
    entries = [dispatch(runner, "disabled", 1, (), 0),
               dispatch(runner, "time_mode", 1, timed, 2),
               dispatch(runner, "temperature_mode", 1, hot, 2),
               dispatch(runner, "separate_latch", 1, special, 2)]
    if [row["counter_limit"] for row in entries[1:]] != [100000, 6000000, 100000] or entries[2]["egt_target"] != 350:
        raise ValueError("expected configured time, temperature-mode maximum and separate-latch timeout")

    limit = entries[1]["counter_limit"]
    expiry = []
    for old_count in (limit, limit + 1):
        result = timer.sample(f"count_{old_count}", bytes_at=((0x200713, 1),),
                              words_at=((0x20072C, limit), (0x200734, old_count)))
        fired = old_count > limit
        timer_state = snapshot(timer)
        stored_count = int.from_bytes(timer.cpu.mem_read(0x200734, 4), "little")
        if (timer_state["expiry"], timer_state["timer_active"], stored_count) != (int(fired), int(not fired), old_count + 1):
            raise ValueError(f"TC2 callback comparison changed at prior count {old_count}")
        expiry.append({"old_count": old_count, "limit": limit, "new_count": stored_count, "expired": fired,
                       "writes": [row for row in result["writes"] if row["address"] in
                                  ("0x200734", "0x200715", "0x200713")]})

    decisions = (
        ("running", timed + rpm, 2),
        ("pedal", timed + rpm + fields(0x2005F0, 1, 4), 3),
        ("zero_rpm", timed, 3),
        ("elapsed_time", timed + rpm + fields(0x200715, expiry[-1]["expired"]), 3),
        ("still_hot_clears_short_timer", hot + rpm + fields(0x200794, 350, 2) + fields(0x200ADB, 1), 2),
        ("at_or_below_target_with_short_timer_expired", hot + rpm + fields(0x200794, 351, 2)
         + fields(0x200ADB, 1), 3),
        ("separate_latch_and_pedal", timed + rpm + special + fields(0x2005F0, 1, 4), 2),
        ("separate_latch_elapsed", timed + rpm + special + fields(0x200715, expiry[-1]["expired"]), 3),
    )
    holds = [dispatch(runner, name, 2, flags, expected) for name, flags, expected in decisions]
    if holds[4]["cold_timer_expiry"] or holds[4]["cold_timer_reset"] or not holds[5]["cold_timer_reset"]:
        raise ValueError("expected the hot path to clear the short timer flags and the cool path to reset its count")
    return {"format": "quadzilla-turbo-timer-state-v1", "raw_sha256": SHA,
            "entries": entries, "hold_decisions": holds, "tc2_expiry": expiry,
            "limits": ["Bounded original dispatcher and TC2 callback runs with supplied SRAM and pin status",
                       "Dispatcher stops at the next iteration or the control call",
                       "No interrupt scheduling, GPIO electrical levels, board routing, or ignition power modeled"]}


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
        parser.exit(1, f"Turbo-timer replay: {error}. Check the exact firmware and Unicorn 2.1.4.\n")
    summary = {"entries": len(report["entries"]), "hold_decisions": len(report["hold_decisions"]),
               "tc2_expiry_cases": len(report["tc2_expiry"]), "output": str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"Four entry, eight hold and two TC2 expiry cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
