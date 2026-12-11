#!/usr/bin/env python3
"""Look up committed Quadzilla V2 Dodge profile and V2.8.4HF AID evidence."""
import argparse
import json
from pathlib import Path

from diff_profiles import extract_aids, tuning_items
from model_aid_ingest import fixed_width

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "vehicles/vehicle_v2_dodge9802.json"
DISPATCH = "audit/data/aid_validation_dispatch.json"
SCALAR = "audit/data/remaining_update_emulation.json"


def read_json(path):
    with (ROOT / path).open(encoding="utf-8-sig") as file:
        return json.load(file)


def lookup(aid):
    dispatch = read_json(DISPATCH)
    row = next(row for row in dispatch["rows"] if row["aid"] == aid)
    vehicle = read_json(PROFILE)
    profile = extract_aids(vehicle).get(aid)
    listed_for_tuning = any(int(item["aid"]) == aid for _, item in tuning_items(vehicle))
    scalar = read_json(SCALAR)
    if dispatch["raw_sha256"] != scalar["raw_sha256"]:
        raise ValueError("firmware evidence hashes disagree")
    contract = next((item for item in scalar["scalar_contracts"] if item["aid"] == aid), None)
    firmware = {
        "wire_value_bytes": fixed_width(aid) if aid < 220 else None,
        "pointer_slot_in_bounds": row["pointer_slot_in_bounds"],
        "staging_address": table_address(row, "staging_pointer"),
        "response_address": table_address(row, "response_pointer"),
        "handler": row["target"],
        "default_handler": row["default_path"],
        "handler_review": row["handler_review"],
        "scalar_contract": contract,
    }
    return {
        "aid": aid,
        "profile_source": PROFILE,
        "profile": profile,
        "listed_for_custom_tuning": listed_for_tuning,
        "raw_sha256": dispatch["raw_sha256"],
        "firmware": firmware,
    }


def table_address(row, field):
    address = row[field]
    return address if row["pointer_slot_in_bounds"] and int(address, 0) else None


def display(result):
    aid = result["aid"]
    profile = result["profile"]
    firmware = result["firmware"]
    print(f"AID {aid}" + (f" - {profile['name']}" if profile else ""))
    if profile:
        lo, hi = profile.get("minValue"), profile.get("maxValue")
        bounds = ""
        if lo not in (None, "") and hi not in (None, ""):
            unit = profile.get("unit", "")
            bounds = f" ({lo} to {hi}{' ' + unit if unit else ''})"
        print(f"V2 Dodge profile: {profile['section']}{bounds}")
    else:
        print("V2 Dodge profile: no declaration")
    listed = "listed" if result["listed_for_custom_tuning"] else "no tuning entry"
    print(f"Custom Tuning: {listed} in the V2 Dodge profile")
    width = firmware["wire_value_bytes"]
    print(f"Wire value width: {width} byte(s)" if width else "Wire value width: variable")
    if firmware["pointer_slot_in_bounds"]:
        absent = "no pointer in table"
        print(f"Staging: {firmware['staging_address'] or absent}")
        print(f"Readback: {firmware['response_address'] or absent}")
    else:
        print("Staging and readback: outside the pointer tables")
    target = firmware["handler"]
    print(f"Validation: default loop at {target}" if firmware["default_handler"] else f"Validation handler: {target}")
    contract = firmware["scalar_contract"]
    if contract:
        print(f"Reviewed handler clamp: {contract['minimum']} to {contract['maximum']} (raw units)")
        print(f"Working value: {contract['working']} ({contract['working_store_bytes']} byte(s))")
    review = firmware["handler_review"] or "docs/AID_REFERENCE.md"
    if not firmware["pointer_slot_in_bounds"]:
        review = "docs/AID_TABLE_BOUNDARY_REVIEW.md"
    print(f"Evidence: {review}")
    print("Scope: V2 Dodge profile and V2.8.4HF offline firmware evidence.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aid", type=int, help="decimal AID, 0 to 255")
    parser.add_argument("--json", action="store_true", help="print the evidence row as JSON")
    args = parser.parse_args(argv)
    if not 0 <= args.aid <= 255:
        parser.error(f"AID {args.aid} is outside 0 to 255")
    try:
        result = lookup(args.aid)
    except (OSError, ValueError, KeyError, StopIteration) as error:
        parser.exit(
            1,
            f"AID {args.aid}: could not read consistent evidence ({error}). "
            "Restore the committed audit data and V2 Dodge profile.\n",
        )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        display(result)


if __name__ == "__main__":
    main()
