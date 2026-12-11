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
COMPOUND = "audit/data/compound_parameter_contracts.json"
APP_WRITE_LABELS = {
    "custom_tuning": "Custom Tuning",
    "settings": "Settings",
    "power_level": "Power Level control",
    "factory_default": "Default Profile",
}
SCALAR_CONSUMERS = {
    17: ("docs/SCALAR_TELEMETRY_REVIEW.md",),
    18: ("docs/BACKDOWN_STRETCH_REVIEW.md",),
    19: ("docs/BACKDOWN_STRETCH_REVIEW.md",),
    22: ("docs/CONTROL_AXIS_CLAMP_REVIEW.md", "docs/REMAINING_AID_UPDATE_REVIEW.md"),
    59: ("docs/SCALAR_TELEMETRY_REVIEW.md",),
    60: ("docs/SCALAR_TELEMETRY_REVIEW.md",),
    61: ("docs/SCALAR_TELEMETRY_REVIEW.md",),
    62: ("docs/SCALAR_TELEMETRY_REVIEW.md",),
    85: ("docs/BACKDOWN_STRETCH_REVIEW.md", "docs/CONTROL_AXIS_CLAMP_REVIEW.md"),
    104: ("docs/CAPTURE_SCALAR_REVIEW.md", "docs/CONTROL_AXIS_CLAMP_REVIEW.md"),
    110: ("docs/BACKDOWN_STRETCH_REVIEW.md", "docs/CONTROL_AXIS_CLAMP_REVIEW.md"),
    111: ("docs/CAPTURE_SCALAR_REVIEW.md",),
    112: ("docs/CONTROL_AXIS_CLAMP_REVIEW.md",),
}


def read_json(path):
    with (ROOT / path).open(encoding="utf-8-sig") as file:
        return json.load(file)


def update_contracts():
    dispatch = read_json(DISPATCH)
    scalar = read_json(SCALAR)
    compound = read_json(COMPOUND)
    if len({dispatch["raw_sha256"], scalar["raw_sha256"], compound["raw_sha256"]}) != 1:
        raise ValueError("firmware evidence hashes disagree")
    scalars = {row["aid"]: row for row in scalar["scalar_contracts"]}
    compounds = {row["aid"]: row for row in compound["entries"]}
    expected = {row["aid"] for row in dispatch["rows"] if not row["default_path"]}
    if scalars.keys() & compounds.keys() or (scalars.keys() | compounds.keys()) != expected:
        raise ValueError("update contract rows do not match the non-default handler inventory")
    return dispatch, scalars, compounds


def scalar_update(row):
    aid = row["aid"]
    width = row["source_bytes_read"]
    echo = f"Writes {row['echo_bytes_written']} byte(s) to {row['echo']}."
    if width != row["transport_bytes"]:
        echo += " The handler ignores the upper input byte and retains the upper readback byte."
    minimum, maximum = row["minimum"], row["maximum"]
    if aid == 22:
        effect = ("For staged values at least 41, store 40. For lower values at most the AID 112 working byte, "
                  "store that working byte plus five modulo 256. Otherwise store the larger of the staged value and 20.")
    elif minimum:
        effect = f"Clamp the consumed value to {minimum}–{maximum}."
    else:
        effect = f"Cap the consumed value at {maximum}."
    working = [{"address": row["working"], "width": row["working_store_bytes"]}]
    if row["derived_word"]:
        working.append({"address": row["derived_word"], "width": 4})
        effect += " Store an additional scaled word using floor(128 × value / 10)."
    if row["sets_byte_200426"]:
        effect += " Set the scalar refresh byte at 0x200426."
    consumers = SCALAR_CONSUMERS.get(aid)
    if consumers is None:
        consumers = ("docs/CAPTURE_SCALAR_REVIEW.md",) if aid <= 136 else ("docs/KNOT_UPDATE_CONSUMER_REVIEW.md",)
    return {"source_bytes_read": width, "working": working, "effect": effect, "readback": echo,
            "consumers": list(consumers)}


def app_write_sources(vehicle):
    params = vehicle["parameters"]
    settings = [int(item["aid"]) for item in params["settings"]]
    # The connection-time Settings walk stops before AID 105 if present.
    init_end = settings.index(105) if 105 in settings else len(settings)
    return {
        "custom_tuning": {int(item["aid"]) for _, item in tuning_items(vehicle)},
        "settings": set(settings[:init_end]),
        "power_level": {int(params.get("powerLevel", {"aid": 9})["aid"])},
        "factory_default": {24},
    }


def summarize_app_sources():
    dispatch, _, _ = update_contracts()
    handlers = {row["aid"] for row in dispatch["rows"] if not row["default_path"]}
    vehicle = read_json(PROFILE)
    sources = app_write_sources(vehicle)
    return {
        "profile_source": PROFILE,
        "raw_sha256": dispatch["raw_sha256"],
        "source_review": "docs/TUNE_FILE_IMPORT_REVIEW.md",
        "non_default_handler_count": len(handlers),
        "aids_by_app_write_source": {name: sorted(aids & handlers) for name, aids in sources.items()},
        "handlers_without_identified_app_write_source": sorted(handlers.difference(*sources.values())),
    }


def lookup(aid):
    dispatch, scalars, compounds = update_contracts()
    row = next(row for row in dispatch["rows"] if row["aid"] == aid)
    vehicle = read_json(PROFILE)
    profile = extract_aids(vehicle).get(aid)
    sources = [name for name, aids in app_write_sources(vehicle).items() if aid in aids]
    contract = scalars.get(aid)
    firmware = {
        "wire_value_bytes": fixed_width(aid) if aid < 220 else None,
        "pointer_slot_in_bounds": row["pointer_slot_in_bounds"],
        "staging_address": table_address(row, "staging_pointer"),
        "response_address": table_address(row, "response_pointer"),
        "handler": row["target"],
        "default_handler": row["default_path"],
        "handler_review": row["handler_review"],
        "scalar_contract": contract,
        "update_contract": scalar_update(contract) if contract else compounds.get(aid),
    }
    return {
        "aid": aid,
        "profile_source": PROFILE,
        "profile": profile,
        "listed_for_custom_tuning": "custom_tuning" in sources,
        "app_write_sources": sources,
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
    sources = ", ".join(APP_WRITE_LABELS[name] for name in result["app_write_sources"])
    print(f"iQuad write sources: {sources or 'none identified in this scope'}")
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
    if contract and contract["minimum"] is not None:
        print(f"Reviewed handler range: {contract['minimum']} to {contract['maximum']} (raw units)")
    update = firmware["update_contract"]
    if update:
        working = ", ".join(f"{f['address']} ({f['width']} B)" for f in update["working"])
        if working:
            print(f"Working fields: {working}")
        print(update["effect"])
        print(update["readback"])
        for path in update["consumers"][:2]:
            print(f"Consumer review: {path}")
    review = firmware["handler_review"] or "docs/AID_REFERENCE.md"
    if not firmware["pointer_slot_in_bounds"]:
        review = "docs/AID_TABLE_BOUNDARY_REVIEW.md"
    print(f"Evidence: {review}")
    print("Scope: V2 Dodge profile and V2.8.4HF offline firmware evidence.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aid", type=int, nargs="?", help="decimal AID, 0 to 255")
    parser.add_argument("--app-sources", action="store_true", help="summarize app write sources for firmware update handlers")
    parser.add_argument("--json", action="store_true", help="print the evidence as JSON")
    args = parser.parse_args(argv)
    if args.app_sources == (args.aid is not None):
        parser.error("provide one AID or use --app-sources")
    if args.aid is not None and not 0 <= args.aid <= 255:
        parser.error(f"AID {args.aid} is outside 0 to 255")
    try:
        result = summarize_app_sources() if args.app_sources else lookup(args.aid)
    except (OSError, ValueError, KeyError, StopIteration) as error:
        parser.exit(
            1,
            f"Could not read consistent AID evidence ({error}). "
            "Restore the committed audit data and V2 Dodge profile.\n",
        )
    if args.json:
        print(json.dumps(result, indent=2))
    elif args.app_sources:
        print(f"V2 Dodge, {result['non_default_handler_count']} firmware handlers")
        for name, aids in result["aids_by_app_write_source"].items():
            print(f"{APP_WRITE_LABELS[name]}: {len(aids)}")
        unlisted = ", ".join(map(str, result["handlers_without_identified_app_write_source"]))
        print(f"No identified iQuad write source: {unlisted or 'none'}")
    else:
        display(result)


if __name__ == "__main__":
    main()
