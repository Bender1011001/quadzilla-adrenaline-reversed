#!/usr/bin/env python3
"""Join timer mode, MCU pin routing and existing arithmetic evidence."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from audit_execution_discovery import direct_transfer
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
IMAGE_BASE = 0x4000
TC_BASE = 0xFFFA0000
TC_STRIDE = 0x40
MODE_SITES = (0x6FD6, 0x702E, 0x7084)
REGISTER_OFFSETS = {"ccr": 0x00, "cmr": 0x04, "ra": 0x14, "rc": 0x1C, "ier": 0x24}
# SAM7S64 datasheet §10.4. This is a silicon pin map, not a PCB connection.
TIOA_PINS = (0, 15, 26)


def decode_mode(cmr):
    """Return the timer fields that establish the selected counting and pin modes."""
    return {"clock_selector": cmr & 7, "waveform": bool(cmr & (1 << 15)),
            "count_mode": (cmr >> 13) & 3, "stop_at_rc": bool(cmr & (1 << 6)),
            "disable_at_rc": bool(cmr & (1 << 7)), "ra_action": (cmr >> 16) & 3,
            "rc_action": (cmr >> 18) & 3, "software_trigger_action": (cmr >> 22) & 3,
            "external_event_edge": (cmr >> 8) & 3, "external_trigger_enabled": bool(cmr & (1 << 12))}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")

    evidence = {}
    for key, name in {"timer": "timer_setup_emulation", "pio": "pio_interrupt_emulation",
                      "clock": "startup_init_emulation", "control": "control_timer_tail_emulation"}.items():
        path = ROOT / "audit/data" / f"{name}.json"
        doc = json.loads(path.read_bytes())
        if doc["raw_sha256"] != SHA:
            raise ValueError(f"wrong image identity in {path.name}")
        evidence[key] = doc

    def read(at, count):
        return raw[at - IMAGE_BASE:at - IMAGE_BASE + count]

    def call(site, target):
        if direct_transfer(site, "thumb", read(site, 4)) != ("BL", target, 14):
            raise ValueError(f"wrong direct call at {site:#x}")

    def write_form(site, width, offset):
        actual = store_form("thumb", int.from_bytes(read(site, 2), "little"))
        if actual is None or (actual["width"], actual["offset"]) != (width, offset):
            raise ValueError(f"wrong store size or offset at {site:#x}")

    def literal(site):
        instruction = int.from_bytes(read(site, 2), "little")
        if instruction & 0xF800 != 0x4800:
            raise ValueError(f"expected literal load at {site:#x}")
        address = ((site + 4) & ~3) + 4 * (instruction & 255)
        return int.from_bytes(read(address, 4), "little")

    def last_write(writes, address):
        rows = [r for r in writes if int(r["address"], 0) == address]
        if not rows:
            raise ValueError(f"no recorded write at {address:#x}")
        return rows[-1]

    timer = evidence["timer"]["cases"][0]["writes"]
    pio = evidence["pio"]["initialization_prefix"][0]["mmio_writes"]
    mux_b = int(last_write(pio, 0xFFFFF474)["value"], 0)
    handoff = int(last_write(pio, 0xFFFFF404)["value"], 0)
    input_mask = int(last_write(pio, 0xFFFFF414)["value"], 0)
    if handoff & (1 << 30) or not input_mask & (1 << 30):
        raise ValueError("PA30 configuration differs from the reviewed PIO input")
    channels = []
    for channel, mode_site, pin in zip(range(3), MODE_SITES, TIOA_PINS):
        base = TC_BASE + TC_STRIDE * channel
        names = ("cmr", "rc", "ier", "ccr") + (("ra",) if channel < 2 else ())
        writes = {name: last_write(timer, base + REGISTER_OFFSETS[name]) for name in names}
        if int(writes["cmr"]["site"], 0) != mode_site:
            raise ValueError(f"TC{channel} setup changed at {mode_site:#x}")
        write_form(mode_site, 4, 4)
        selected = bool(mux_b & handoff & (1 << pin))
        channels.append({"channel": channel, "setup_writes": writes,
                         "mode": decode_mode(int(writes["cmr"]["value"], 0)),
                         "tioa_pin": f"PA{pin}", "tioa_routed_to_pad": selected})

    call(0x538A, 0x6FA0)
    if {at: literal(at) for at in (0x5388, 0x53A2, 0x53AA, 0x745A)} != {
            0x5388: TC_BASE, 0x53A2: 0x200789, 0x53AA: 0x200788, 0x745A: 0x200788}:
        raise ValueError("TC0 address or foreground/callback flags changed")
    write_form(0x6FA6, 4, 0x1C)
    write_form(0x53A8, 1, 0)
    write_form(0x53B0, 1, 0)
    for site in (0x746C, 0x7470):
        write_form(site, 4, 0)
    both = evidence["pio"]["pio_handler"][-1]["mmio_writes"][:2]
    if [(r["site"], r["address"], r["value"]) for r in both] != [
            ("0x746c", "0xfffa0040", "0x5"), ("0x7470", "0xfffa0000", "0x5")]:
        raise ValueError("PA30 callback timer write order changed")

    clock = evidence["clock"]["clock_setup"]["mmio_writes"]
    pll = int(last_write(clock, 0xFFFFFC2C)["value"], 0)
    master = int(last_write(clock, 0xFFFFFC30)["value"], 0)
    if master != 7 or pll != 0x00481C0E or any(c["mode"]["clock_selector"] != 0 for c in channels):
        raise ValueError("clock arithmetic assumes master from PLL /2 and TIMER_CLOCK1")
    timer_to_crystal = Fraction(((pll >> 16) & 0x7FF) + 1, (pll & 255) * 4)
    rates = [int(last_write(timer, TC_BASE + TC_STRIDE * i + 0x1C)["value"], 0) for i in range(3)]
    clock_cases = []
    for crystal_hz in (18400000, 18432000):
        timer_hz = crystal_hz * timer_to_crystal
        clock_cases.append({"assumed_crystal_hz": crystal_hz, "tc_clock_hz": round(float(timer_hz), 3),
                            "tc0_tc1_initial_high_us": round(float(Fraction((rates[0] - 3) * 1000000, timer_hz)), 6),
                            "tc2_compare_interval_us": round(float(Fraction(rates[2] * 1000000, timer_hz)), 6)})

    probes = []
    for row in evidence["control"]["cases"]:
        r6 = row["effective_stretch_r6"]
        bus = (24 * r6 + 3) & 0xFFFFFFFF
        if bus != row["computed_rc"] or any(int(x, 0) != bus for x in row["tc0_rc_writes"]):
            raise ValueError("TC0 argument differs from the checked firmware arithmetic")
        rc = bus & 0xFFFF
        probes.append({"inputs": row["input"], "r6": r6, "rc_bus_value": hex(bus),
                       "rc_low_16": rc, "write_observed": bool(row["tc0_rc_writes"]),
                       "high_ticks_if_triggered": rc - 3 if rc > 3 and row["tc0_rc_writes"] else None})

    tc1_reset = last_write(evidence["timer"]["callbacks"][1]["writes"], TC_BASE + TC_STRIDE + 0x1C)
    if int(tc1_reset["value"], 0) != 0x2583:
        raise ValueError("TC1 callback compare value changed")
    return {"format": "quadzilla-timer-pin-signal-flow-v1", "raw_sha256": SHA,
            "channels": channels, "pa30_trigger_writes": both, "clock_cases": clock_cases,
            "timer_to_crystal_ratio": str(timer_to_crystal), "control_probes": probes,
            "tc1_callback_compare_write": tc1_reset,
            "limits": ["Datasheet interpretation of exact setup writes and selected control paths",
                       "Pulse estimates assume uninterrupted counting through RA and RC with unchanged setup",
                       "MCU pad selection does not identify an external board net or pump waveform"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Timer pin audit: {error}. Check the image and evidence files.\n")
    summary = {"channels": len(report["channels"]), "control_probes": len(report["control_probes"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Three timer channels and seven control probes. Evidence: {args.output}")


if __name__ == "__main__":
    main()
