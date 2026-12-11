#!/usr/bin/env python3
"""Find the evidence and call sites for a reviewed V2.8.4HF execution address."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COPY_SOURCE, COPY_RUNTIME = 0xB114, 0x200C84
COPY_LENGTH = 0xA4
COPIED_BOUNDS = {0xB114: 0xB122, 0xB124: 0xB17C, 0xB18C: 0xB1B0}
LABEL_FILES = ("execution_entry_catalog", "entry_adjudications", "reviewed_instruction_ranges",
               "execution_discovery_audit")
CONTRACT_FILES = ("control_function_reviews", "integer_function_reviews", "soft_float_function_reviews",
                  "uart_function_reviews", "system_function_reviews", "app_function_reviews",
                  "control_peripheral_function_reviews", "startup_peripheral_function_reviews")


class EntryLookupError(ValueError):
    pass


def evidence():
    sources = {name: json.loads((ROOT / "audit/data" / f"{name}.json").read_bytes())
               for name in LABEL_FILES + CONTRACT_FILES}
    if len({doc["raw_sha256"] for doc in sources.values()}) != 1:
        raise ValueError("inconsistent V2.8.4HF evidence hashes")
    return sources


def contract_index(sources):
    contracts = {}
    for name in CONTRACT_FILES:
        for row in sources[name]["entries"]:
            entry = row["entry"]
            if entry in contracts:
                raise ValueError(f"multiple structured contracts for {entry}")
            contracts[entry] = {**row, "source": f"audit/data/{name}.json"}
    return contracts


def contract_coverage():
    sources = evidence()
    baseline = sources["execution_entry_catalog"]["entries"]
    supplemental = sources["entry_adjudications"]["entries"]
    known = {r["entry"] for r in baseline} | {r["start"] for r in supplemental}
    contracts = contract_index(sources)
    if contracts.keys() - known:
        raise ValueError("a structured contract has no cataloged source entry")
    missing = sorted(known - contracts.keys(), key=lambda value: int(value, 0))
    return {"raw_sha256": sources["execution_entry_catalog"]["raw_sha256"], "known_source_entries": len(known),
            "structured_contracts": len(contracts), "entries_without_structured_contract": len(missing),
            "missing_structured_contracts": missing,
            "artifact_counts": {f"audit/data/{name}.json": len(sources[name]["entries"]) for name in CONTRACT_FILES}}


def normalized_address(address):
    if COPY_RUNTIME <= address < COPY_RUNTIME + COPY_LENGTH:
        return COPY_SOURCE + address - COPY_RUNTIME
    return address


def inside(address, row):
    return int(row["start"], 0) <= address < int(row["end"], 0)


def lookup(address):
    sources = evidence()
    base, supplement, manifest, transfers = (sources[name] for name in LABEL_FILES)
    candidate = normalized_address(address) & ~1
    key = hex(candidate)
    baseline = next((row for row in base["entries"] if row["entry"] == key), None)
    additional = next((row for row in supplement["entries"] if row["start"] == key), None)
    if baseline is None and additional is None:
        containing = next((r for r in manifest["ranges"] if inside(candidate, r)), None)
        if containing:
            entry = containing["entry"]
            raise EntryLookupError(f"{address:#x} is inside a reviewed instruction range. Query its listed entry {entry}.")
        raise EntryLookupError(f"{address:#x} has no reviewed entry record. See docs/FULL_ANALYSIS_PROGRESS.md.")
    span = next((r for r in manifest["ranges"] if inside(candidate, r)), None)
    if span is None and candidate in COPIED_BOUNDS:
        span = {"entry": key, "start": key, "end": hex(COPIED_BOUNDS[candidate]), "isa": "thumb",
                "evidence": ["audit/data/startup_persistence_binaryninja.json", "docs/STARTUP_PERSISTENCE_REVIEW.md"]}
    if span is None:
        raise ValueError(f"missing reviewed instruction span for {key}")
    isa = span["isa"]
    if (address & 1) and isa != "thumb":
        raise EntryLookupError(f"{address:#x} supplies the Thumb pointer bit for an ARM entry. Query {key}.")
    labels = baseline["semantics"] if baseline else []
    contract = contract_index(sources).get(key)
    runtime_alias = None
    if COPY_SOURCE <= candidate < COPY_SOURCE + COPY_LENGTH:
        runtime_alias = hex(COPY_RUNTIME + candidate - COPY_SOURCE)
    edges = [r for r in transfers["direct_transfers"] if r["source_target"] == key]
    tool_calls = baseline["calls"]["outgoing"] if baseline else []
    return {"queried_address": hex(address), "source_entry": key, "isa": isa, "runtime_alias": runtime_alias,
            "role": labels[0]["label"] if labels else additional["role"],
            "entry_status": baseline["adjudication"] if baseline else additional["status"],
            "raw_sha256": base["raw_sha256"],
            "assurance": labels[0]["assurance"] if labels else (contract or {}).get("confidence"),
            "role_evidence": list(dict.fromkeys(path for label in labels for path in label["evidence"])),
            "containing_instruction_span": span, "supplemental_adjudication": additional,
            "direct_incoming_transfers": edges,
            "catalog_call_targets": tool_calls,
            "baseline_referenced_regions": baseline["reference_region_counts"] if baseline else {},
            "contract": contract,
            "numeric_contract": {field: contract[field] for field in
                                 ("inputs", "outputs", "side_effects", "limits", "evidence")}
            if contract and contract["source"] == "audit/data/soft_float_function_reviews.json" else None}


def print_entry(row):
    print(f"{row['source_entry']} ({row['isa'].upper()})  {row['role']}")
    print(f"Entry account: {row['entry_status'].replace('_', ' ')}")
    if row["runtime_alias"]:
        print(f"Runtime alias: {row['runtime_alias']}")
    span = row["containing_instruction_span"]
    paths = row["role_evidence"].copy()
    if span:
        print(f"Containing instruction span: {span['start']} to {span['end']} (exclusive end)")
        paths.extend(span["evidence"])
    contract = row["contract"]
    if contract:
        print(f"Inputs: {contract['inputs']}")
        print(f"Outputs: {contract['outputs']}")
        print(f"Side effects: {contract['side_effects']}")
        paths.extend(contract["evidence"])
    if row["supplemental_adjudication"]:
        for limit in row["supplemental_adjudication"]["limits"][:2]:
            print(limit)
    incoming = row["direct_incoming_transfers"]
    shown = ", ".join(f"{item['site']} ({item['kind']})" for item in incoming[:8])
    print(f"Audited incoming direct transfers: {shown or 'none found'}")
    if len(incoming) > 8:
        print(f"{len(incoming) - 8} further transfers in --json.")
    links = list(dict.fromkeys(p for p in paths if p.startswith("docs/")))
    for path in links[:4]:
        print(f"Review: {path}")
    print("Scope: source-bound V2.8.4HF evidence. Runtime reachability depends on the documented context.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("address", nargs="?", type=lambda value: int(value, 0),
                        help="source entry or its runtime alias, for example 0x4d38")
    target.add_argument("--coverage", action="store_true", help="report coverage of structured entry contracts")
    parser.add_argument("--json", action="store_true", help="print the complete evidence row as JSON")
    args = parser.parse_args(argv)
    try:
        row = contract_coverage() if args.coverage else lookup(args.address)
    except EntryLookupError as error:
        parser.exit(1, str(error) + "\n")
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"Could not read consistent execution evidence ({error}). Restore the committed audit data.\n")
    if args.json:
        print(json.dumps(row, indent=2))
    elif args.coverage:
        print(f"{row['structured_contracts']}/{row['known_source_entries']} recorded source entries have structured contracts.")
        if row["entries_without_structured_contract"]:
            print(f"{row['entries_without_structured_contract']} have no structured row. Use --coverage --json for addresses.")
    else:
        print_entry(row)


if __name__ == "__main__":
    main()
