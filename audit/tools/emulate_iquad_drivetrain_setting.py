#!/usr/bin/env python3
"""Replay the ordinary iQuad drivetrain setting through the original firmware."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_drivetrain_readback import DrivetrainReplay, RXB0, RXB1, SHA, add_crc, original_rpm, wheel_speed


def formatter_tenths(text):
    """Reproduce Float(String), float-to-double, multiply by 10, then truncate."""
    binary32, = struct.unpack("<f", struct.pack("<f", float(text)))
    return int(binary32 * 10.0)


def run_case(raw, label, text, selectors, sent_tenths, next_values):
    replay = DrivetrainReplay(raw)
    replay.capture(RXB0, original_rpm())
    record = wheel_speed(9)
    replay.capture(RXB1, record)
    before = replay.readback("before_setting")
    value = bytes((6, *selectors)) + struct.pack("<H", sent_tenths) + b"\0"
    replay.receive_setting(add_crc(bytes((8, 226)) + value))
    if bytes(replay.cpu.mem_read(0x200AEC, 6)) != value:
        raise ValueError(f"staging bytes differ for {label}")
    expected_selectors = bytes(selector if selector < limit else default
                               for selector, limit, default in zip(selectors, (3, 5), (0, 4), strict=True))
    bits, = struct.unpack("<I", struct.pack("<f", sent_tenths / 10))
    if replay.cpu.mem_read(0x2006E6, 2) != expected_selectors or replay.word(0x2006E8) != bits:
        raise ValueError(f"the original handler did not store the expected settings for {label}")
    ack = replay.transmissions.copy()
    if ack != [{"site": "0x71e8", "address": "0x200890", "frame": add_crc(bytes((0x22, 226))).hex()}]:
        raise ValueError(f"the original scheduler did not stage the expected AID-only ACK for {label}")
    retained = replay.readback("after_setting_before_new_speed")
    replay.capture(RXB1, record)
    updated = replay.readback("after_new_speed")
    if tuple(updated["reply_values"].values()) != next_values:
        raise ValueError(f"unexpected drivetrain readback after a new speed record for {label}")
    return {"case": label, "setting_text": text, "sent_tenths": sent_tenths, "staged_value_bytes": value.hex(),
            "working_selectors": list(expected_selectors), "working_circumference_f32_bits": hex(bits),
            "ack_descriptor": ack[0], "readbacks": [before, retained, updated]}


def audit(raw, root=Path(__file__).resolve().parents[2]):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    profile = json.loads((root / "vehicles/vehicle_v2_dodge9802.json").read_bytes())
    setting = next(a for a in profile["parameters"]["settings"] if int(a["aid"]) == 226)
    low, high = (int(round(setting[key] * 10)) for key in ("minValue", "maxValue"))
    reduced = []
    for tenths in range(low, high + 1):
        text = f"{tenths // 10}.{tenths % 10}"
        actual = formatter_tenths(text)
        if actual == tenths - 1:
            reduced.append(tenths)
        elif actual != tenths:
            raise ValueError(f"unexpected formatter result for {text}")

    ack_contract = json.loads((root / "audit/data/aid_validation_dispatch.json").read_bytes())["rows"][226]
    if int(ack_contract["response_pointer"], 0) != 0 or int(ack_contract["staging_pointer"], 0) != 0x200AEC:
        raise ValueError("reconcile the original AID 226 staging and response pointer slots")
    cases = [run_case(raw, "app_95_7", "95.7", (0, 4), formatter_tenths("95.7"), (4, 242, 0, 100)),
             run_case(raw, "exact_957_comparison", "95.7", (0, 4), 957, (5, 3, 0, 0)),
             run_case(raw, "app_no_selection", "95.7", (100, 100), formatter_tenths("95.7"), (4, 242, 0, 100)),
             run_case(raw, "app_120_9_selected_ratios", "120.9", (2, 1), formatter_tenths("120.9"), (6, 1, 0, 0))]
    return {"format": "quadzilla-iquad-drivetrain-setting-v1", "raw_sha256": SHA,
            "formatter_domain": {"profile_bounds_tenths": [low, high], "count": high - low + 1,
                                 "one_tenth_lower_inputs": reduced, "unchanged_count": high - low + 1 - len(reduced)},
            "fixtures": {"rpm": 1200, "fef1_speed_high_byte": 9}, "cases": cases,
            "limits": ["Ordinary iQuad formatter arithmetic is modeled for one-decimal strings in the V2 Dodge profile range.",
                       "The original firmware starts from defaults with supplied startup readiness and completed CAN and serial buffers.",
                       "ACK bytes are captured at the original PDC transmit-count write. Android JNI, Bluetooth, elapsed time and road behavior are unmeasured."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print a compact result as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, StopIteration) as error:
        parser.exit(1, f"iQuad drivetrain setting: {error}. Check the exact image, profile and Unicorn 2.1.4.\n")
    reduced = len(report["formatter_domain"]["one_tenth_lower_inputs"])
    summary = {"input_values_one_tenth_lower": reduced, "total_inputs": report["formatter_domain"]["count"],
               "firmware_cases": len(report["cases"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Replayed four settings. {reduced} formatter inputs encode one tenth lower. Evidence: {args.output}")


if __name__ == "__main__":
    main()
