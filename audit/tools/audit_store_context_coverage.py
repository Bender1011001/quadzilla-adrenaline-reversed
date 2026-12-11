#!/usr/bin/env python3
"""Join V2.8.4HF store contracts and inspect SRAM or AIC addresses."""
import argparse
from collections import Counter
import json
from pathlib import Path

from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TARGET = 0x2005F0
SRAM_START = 0x200000
SRAM_END = 0x204000
AIC_START = 0xFFFFF000
AIC_END = 0xFFFFF14C
FORMATS = {
    "dispatcher_store_context": "previous_unresolved_now_classified",
    "control_store_context": "previously_unresolved_sites",
    "peripheral_store_context": None,
    "buffer_store_context": "previous_unresolved_now_classified",
}
BUFFER_BINDINGS = {
    "response list binding": ("response", "list"),
    "response count binding": ("response", "count"),
    "queue_filter list binding": ("queue_filter", "list"),
    "queue_filter count binding": ("queue_filter", "count"),
    "queue_copy list binding": ("queue_copy", "list"),
    "queue_copy count binding": ("queue_copy", "count"),
}


def unique_sites(rows, name):
    result = {row["site"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"{name} repeats a store site")
    return result


def ranges_for(row, starters, width):
    return [(int(a, 0), int(a, 0)+row[width]) for a in starters]


def buffer_ranges(row, doc):
    binding = row["ordinary_binding"]
    if row["status"] == "open":
        return None
    if row["status"] in ("local-stack", "caller-stack", "conditional-local-stack"):
        return []
    if row["status"] not in ("global", "conditional-global"):
        raise ValueError(f"unrecognized buffer context at {row['site']}")
    envelope = row["max_destination_span_bytes"]
    if isinstance(binding, list):
        return [(int(r["start"], 0), int(r["end_exclusive"], 0)) for r in binding]
    if binding in BUFFER_BINDINGS:
        group, field = BUFFER_BINDINGS[binding]
        addresses = {entry[field] for entry in doc["callers"][group]}
        return ranges_for(row, sorted(addresses), "max_destination_span_bytes")
    if binding and binding.startswith("0x"):
        lo, _, hi = binding.partition("..")
        start = int(lo, 0)
        if hi:
            return [(start, int(hi, 0)+row["form"]["width"])]
        return [(start, start+envelope)]
    raise ValueError(f"unhandled buffer binding at {row['site']}: {binding}")


def compact_intersections(ranges, target, width):
    intersections = []
    for lo, hi in sorted(set(ranges)):
        if not 0 <= lo < hi <= 0x100000000:
            raise ValueError("invalid destination interval")
        if hi <= target or lo >= target+width:
            continue
        item = {"start": hex(lo), "end_exclusive": hex(hi)}
        if intersections and int(intersections[-1]["end_exclusive"], 0) >= lo:
            intersections[-1]["end_exclusive"] = hex(max(hi, int(intersections[-1]["end_exclusive"], 0)))
        else:
            intersections.append(item)
    return intersections


def audit(root=ROOT, target=DEFAULT_TARGET, width=4):
    sram = SRAM_START <= target <= SRAM_END - width
    aic = AIC_START <= target <= AIC_END - width
    if width not in (1, 2, 4) or not (sram or aic) or target % width:
        raise ValueError(f"{target:#x} is not an aligned {width}-byte SAM7S64 SRAM or AIC address")
    docs = {}

    def load(name):
        filename = root / "audit/data" / f"{name}.json"
        value = json.loads(filename.read_bytes())
        if value["raw_sha256"] != SHA:
            raise ValueError(f"image identity mismatch in {filename.name}")
        docs[name] = value
        return value

    inventory = unique_sites(load("store_inventory")["stores"], "global inventory")
    baseline = load("thumb_store_provenance")
    broad = unique_sites(baseline["stores"], "broad Thumb analysis")
    excluded = unique_sites(baseline["excluded_store_sites"], "broad exclusions")
    if broad.keys() & excluded.keys() or (broad.keys() | excluded.keys()) != inventory.keys():
        raise ValueError("the broad Thumb domain and its exclusions must partition the global inventory")
    enriched = {}
    for name, field in FORMATS.items():
        doc = load(name)
        sites = unique_sites(doc["stores"], name)
        selected = doc[field] if field else sites
        for site in selected:
            if site not in broad or broad[site]["status"] != "unresolved" or site in enriched:
                raise ValueError(f"unexpected or repeated broad remediation at {site}")
            row = sites[site]
            if row.get("form", row.get("raw_form")) != inventory[site]["form"]:
                raise ValueError(f"contextual store form differs at {site}")
            enriched[site] = (name, row)
    template = load("arm_template_store_contracts")
    outside = unique_sites(template["stores"], "ARM and copied Thumb analysis")
    if outside.keys() != excluded.keys():
        raise ValueError("ARM/copy review must account for every previously excluded site")
    for site, row in outside.items():
        if row["isa"] != inventory[site]["isa"] or row["form"] != inventory[site]["form"]:
            raise ValueError(f"ARM/copy review store form differs at {site}")

    results = {}
    by_source = Counter()
    stack = []
    possible = []
    unresolved = []
    for site in sorted(inventory, key=lambda value: int(value, 0)):
        if site in outside:
            name = "arm_template_store_contracts"
            row = outside[site]
            if row["kind"] == "fixed":
                ranges = ranges_for(row, [row["address"]], "byte_count")
            elif row["kind"] == "stack-relative":
                ranges = []
            elif row["kind"] == "bounded-computed" and site == "0xb13c":
                binding = template["page_writer_normal_caller"]["write_range"]
                ranges = [(int(binding["start"], 0), int(binding["end"], 0))]
            else:
                raise ValueError(f"unsupported ARM/copy destination at {site}")
        elif site in enriched:
            name, row = enriched[site]
            if name == "buffer_store_context":
                ranges = buffer_ranges(row, docs[name])
            elif name == "control_store_context":
                if row["kind"] in ("stack-relative", "conditional-stack-offset-set"):
                    if not row.get("entry_sp_offsets"):
                        raise ValueError(f"missing stack offsets at {site}")
                elif not row.get("addresses"):
                    raise ValueError(f"missing control-store addresses at {site}")
                ranges = ranges_for(row, row.get("addresses", ()), "width")
            elif name == "peripheral_store_context":
                ranges = ranges_for(row, row["addresses"], "byte_count")
            else:
                addresses = row.get("addresses", [row["address"]] if row["address"] else [])
                if not addresses and row["status"] != "stack-relative":
                    raise ValueError(f"missing dispatcher addresses at {site}")
                ranges = ranges_for(row, addresses, "byte_count")
        else:
            name = "thumb_store_provenance"
            row = broad[site]
            if row["status"] == "fixed":
                ranges = ranges_for(row, [row["address"]], "byte_count")
            elif row["status"] == "stack-relative":
                ranges = []
            elif row["status"] in ("unresolved", "unreached-by-local-CFG"):
                ranges = None
            else:
                raise ValueError(f"unsupported baseline destination at {site}")
        by_source[name] += 1
        results[site] = name
        if ranges is None:
            unresolved.append(site)
        elif not ranges:
            stack.append(site)
        else:
            overlaps = compact_intersections(ranges, target, width)
            if overlaps:
                possible.append({"site": site, "evidence": f"audit/data/{name}.json",
                                 "overlapping_destination_intervals": overlaps})

    open_contexts = {r["site"] for r in docs["buffer_store_context"]["stores"] if r["status"] == "open"}
    if set(unresolved) != open_contexts:
        raise ValueError("unresolved stores disagree with reviewed open buffer contexts")
    external = []
    if "0x7d6c" in open_contexts:
        staging = load("generic_writer_footprints")["in_bounds_union"]
        ranges = [(int(r["start"], 0), int(r["end_exclusive"], 0)) for r in staging]
        external.append({"site": "0x7d6c", "evidence": "audit/data/generic_writer_footprints.json",
                         "scope": "Resolved staging stores with an intact image pointer table, in-table AIDs and intact payload/frame state",
                         "overlaps_within_that_scope": bool(compact_intersections(ranges, target, width)),
                         "intervals": staging})
    address_limit = ("CPU-address comparisons use the reviewed SRAM mapping; physical remap, DMA, unrelated indirect entries and alternate caller state are outside this comparison"
                     if sram else "AIC comparisons use CPU store addresses and recorded scopes; hardware-selected vectors, register semantics, DMA and alternate caller state remain separate")
    return {"format": "quadzilla-store-context-coverage-v1", "raw_sha256": SHA,
            "target_range": {"start": hex(target), "end_exclusive": hex(target+width)},
            "inventory_sites": len(inventory), "broad_fixed_or_stack_sites": by_source["thumb_store_provenance"]-len(unresolved),
            "broad_unresolved_with_scoped_contracts": len(enriched),
            "arm_and_template_sites_with_scoped_contracts": len(outside),
            "no_contextual_global_bound": unresolved, "stack_relative_sites": len(stack),
            "evidence_by_site": results, "sites_by_evidence": dict(by_source),
            "overlap_candidates_under_recorded_contexts": possible,
            "separate_bounded_witnesses": external,
            "limits": [
                "Normal entries, caller register and frame integrity, immutable code, documented dispatch sets and pointer-slot assumptions apply",
                "Stack-relative rows are reported as stack addresses under a separate valid, disjoint stack premise",
                "Some response/queue contracts additionally assume their admitted counts; wider count producers and aliases remain open",
                address_limit,
                "Overlap candidates are context-dependent. This does not prove global writer exclusion or interleaving stability",
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--address", type=lambda value: int(value, 0), default=DEFAULT_TARGET,
                        help="aligned SRAM address to compare, default 0x2005F0")
    parser.add_argument("--width", type=int, choices=(1, 2, 4), default=4,
                        help="compare this number of bytes, default 4")
    parser.add_argument("--output", type=Path, help="save the full evidence ledger")
    parser.add_argument("--json", action="store_true", help="print summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(target=args.address, width=args.width)
        if args.output:
            args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Store address coverage: {error}. Check the requested SRAM address and committed audit files.\n")
    summary = {"target_range": report["target_range"], "store_sites": report["inventory_sites"],
               "scoped_thumb": report["broad_unresolved_with_scoped_contracts"],
               "scoped_arm_and_template": report["arm_and_template_sites_with_scoped_contracts"],
               "unresolved": report["no_contextual_global_bound"],
               "overlap_candidates": [row["site"] for row in report["overlap_candidates_under_recorded_contexts"]]}
    if args.output:
        summary["output"] = str(args.output)
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"{summary['store_sites']} store sites. Extra contracts cover {summary['scoped_thumb']} Thumb and "
              f"{summary['scoped_arm_and_template']} ARM/copied Thumb sites.")
        print(f"{summary['target_range']['start']} overlap candidates: {summary['overlap_candidates']}. "
              f"Unresolved: {summary['unresolved']}.")
        if args.output:
            print(f"Full evidence: {args.output}")


if __name__ == "__main__":
    main()
