#!/usr/bin/env python3
"""Check how ordinary iQuad tune numbers reach V2.8.4HF working and reply fields."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from emulate_drivetrain_readback import SHA
from emulate_hidden_setting_readbacks import HiddenReplay
from aid_lookup import lookup, read_json, PROFILE
from diff_profiles import tuning_items


def encoded_number(text, factor, offset):
    factor, offset = (struct.unpack("<f", struct.pack("<f", value))[0] for value in (factor, offset))
    return int((float(text) - offset) / factor)


def report_profile(items):
    cases = []
    for aid, item in sorted(items.items()):
        factor = float(item.get("multiplyFactor", 1))
        if factor == 1:
            continue
        limit = int(float(item["maxValue"]) * 10)
        if factor != 0.1 or float(item["minValue"]) != 0 or int(item["decimalDigits"]) != 1:
            raise ValueError(f"AID {aid} does not match the reviewed one-decimal input domain")
        expected = list(range(limit))
        encoded = [encoded_number(f"{value // 10}.{value % 10}", factor, 0) for value in range(1, limit + 1)]
        if encoded != expected:
            raise ValueError(f"reconcile the positive one-decimal formatter cases for AID {aid}")
        cases.append({"aid": aid, "name": item["name"], "positive_values_checked": limit, "one_raw_unit_lower": len(encoded)})
    if len(cases) != 8:
        raise ValueError("reconcile the profile's eight one-decimal timing fields")
    return cases


def run_case(raw, item, aid, text, exact, expected_reply):
    lookup_row = lookup(aid)
    firmware = lookup_row["firmware"]
    width = firmware["wire_value_bytes"]
    response = int(firmware["response_address"], 0)
    encoded = encoded_number(text, float(item.get("multiplyFactor", 1)), float(item.get("offset", 0)))
    supplied = encoded if exact is None else exact
    replay = HiddenReplay(raw)
    replay.send(aid, supplied.to_bytes(width, "little"))
    values = replay.request(aid, width, response)
    if int.from_bytes(bytes(values), "little") != expected_reply:
        raise ValueError(f"unexpected original AID {aid} response after sending raw {supplied}")
    working = []
    for field in firmware["update_contract"]["working"]:
        working.append({**field, "value": int.from_bytes(replay.cpu.mem_read(int(field["address"], 0), field["width"]), "little")})
    return {"aid": aid, "input_text": text, "case": "app_formatter" if exact is None else "exact_raw_comparison",
            "raw": supplied, "reply": expected_reply, "working": working}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    items = {int(row["aid"]): row for _, row in tuning_items(read_json(PROFILE))}
    if len(items) != 43 or set(int(row["formatter"]) for row in items.values()) != {0}:
        raise ValueError("reconcile the standard V2 Dodge Custom Tuning formatter list")
    cases = ((17, "0.1", None, 0), (17, "0.1", 1, 1), (61, "8.0", None, 79),
             (137, "10.0", None, 99), (137, "10.0", 100, 100), (138, "26.0", None, 259),
             (139, "30.0", None, 299), (85, "1000", None, 1000), (85, "1200", None, 1200),
             (15, "15", None, 14), (111, "0", None, 1))
    return {"format": "quadzilla-iquad-tune-numbers-v1", "raw_sha256": SHA, "profile": PROFILE,
            "custom_tuning_numeric_items": len(items), "tenth_scaled_fields": report_profile(items),
            "static_app_evidence": {
                "apk_sha256": "aaa74676736ed016e3f698893b7cfa926b247ae2070a6eab4d57e9d03b6da54a",
                "app_version": "2.1.0",
                "method_names": ["EditTuningProfileActivity.editTuning", "EditAttributeActivity$1.onClick",
                                 "MainActivity.activateTuningProfile", "QuadAttribute.loadAttributes",
                                 "AVNumberFormatter.allocAVFromFormatterData"],
                "java_tenth_arithmetic": "(long) (Double.parseDouble(text) / (double) 0.1f)",
            },
            "cases": [run_case(raw, items[aid], aid, text, exact, reply) for aid, text, exact, reply in cases],
            "limits": ["The formatter model covers the supplied finite decimal strings and reviewed profile factors, not Java's entire numeric parser.",
                       "The original module receives completed setting values into a controlled startup state. Android and radio delivery are not executed.",
                       "Working values and replies are local firmware observations. Physical timing, fueling and installed behavior remain unmeasured."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print a compact result as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as error:
        parser.exit(1, f"Tune number replay: {error}. Check the exact image, profile evidence and Unicorn 2.1.4.\n")
    summary = {"tenth_scaled_fields": len(report["tenth_scaled_fields"]), "firmware_cases": len(report["cases"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked numeric formatting and eleven firmware paths. Evidence: {args.output}")


if __name__ == "__main__":
    main()
