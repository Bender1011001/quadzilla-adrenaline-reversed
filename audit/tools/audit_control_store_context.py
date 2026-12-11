#!/usr/bin/env python3
"""Resolve selected control and filter stores from the original Thumb code."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_callback_store_contracts import analyze
from audit_callback_transitive_stores import arm_edges
from audit_execution_discovery import direct_transfer
from audit_remaining_literals import literal_target
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
BASE = 0x4000
FILTER_CALLS = {
    0x41F0: (0x425A, 0x4284, 0x42B0, 0x42DC),
    0x4650: (0x5574,),
    0x4674: (0x54DA,),
}
BODY_ENTRIES = {
    0x414C: (), 0x41F0: FILTER_CALLS[0x41F0], 0x4214: (0x76CE,),
    0x4650: FILTER_CALLS[0x4650], 0x4674: FILTER_CALLS[0x4674],
    0x46D0: (0x55AC,), 0x48E8: (0x5302,), 0x4B38: (0x52D2,),
    0x4D38: (0x525E,), 0x50F0: (0x76E0,),
}
FIXED_BODY_SITES = {
    0x48E8: (0x4936, 0x4938), 0x4B38: (0x4CC2,),
    0x4D38: (0x4EBE,), 0x50F0: (0x5156, 0x5176),
}


def audit(raw, root=ROOT):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")

    evidence = {}

    def load(name):
        if name not in evidence:
            path = root / "audit/data" / f"{name}.json"
            data = json.loads(path.read_bytes())
            if data["raw_sha256"] != SHA:
                raise ValueError(f"{path.name} has a different image hash")
            evidence[name] = data
        return evidence[name]

    def read(address, size):
        if not BASE <= address <= BASE + len(raw) - size:
            raise ValueError(f"image read outside the supplied range at {address:#x}")
        return int.from_bytes(raw[address-BASE:address-BASE+size], "little")

    def validate_halfwords(address, expected):
        for offset, value in enumerate(expected):
            site = address + 2 * offset
            if read(site, 2) != value:
                raise ValueError(f"unexpected Thumb instruction at {site:#x}")

    def literal(site):
        address = literal_target(site, "thumb", read(site, 2))
        if address is None:
            raise ValueError(f"expected a PC-relative load at {site:#x}")
        return read(address, 4)

    bodies = {entry: {} for entry in BODY_ENTRIES}
    for span in load("reviewed_instruction_ranges")["ranges"]:
        entry = int(span["entry"], 0)
        if entry not in bodies:
            continue
        lo, hi = int(span["start"], 0), int(span["end"], 0)
        decoder = Path(span["decoder_artifact"]).stem
        block = next(row for row in load(decoder)["ranges"]
                     if int(row["start"], 0) <= lo < hi <= int(row["end"], 0))
        cursor = lo
        for row in block["instructions"]:
            site = int(row["address"], 0)
            if lo <= site < hi:
                if site != cursor or site in bodies[entry] or row["length"] not in (2, 4):
                    raise ValueError(f"invalid accepted instruction boundary at {site:#x}")
                bodies[entry][site] = row
                cursor += row["length"]
        if cursor != hi or span["isa"] != "thumb":
            raise ValueError(f"invalid Thumb span at {lo:#x}")

    transfer = load("indirect_transfer_provenance")
    direct = load("execution_discovery_audit")["direct_transfers"]
    catalog = {int(r["entry"], 0) for r in load("execution_entry_catalog")["entries"]}
    catalog.update(int(r["start"], 0) for r in load("entry_adjudications")["entries"])
    for entry, body in bodies.items():
        actual = []
        for edge in direct:
            source, target = int(edge["site"], 0), int(edge["source_target"], 0)
            if target in body and source not in body:
                op = raw[source-BASE:source-BASE+4]
                if target != entry or edge["isa"] != "thumb" or direct_transfer(source, "thumb", op) != ("BL", entry, 14):
                    raise ValueError(f"unreviewed ingress into {entry:#x} from {source:#x}")
                actual.append(source)
        if sorted(actual) != list(BODY_ENTRIES[entry]) or (body.keys() & catalog) - {entry}:
            raise ValueError(f"entry or direct caller inventory changed for {entry:#x}")
        for row in transfer["other_pc_writes"]:
            if int(row["site"], 0) not in body and any(int(a, 0) in body for a in row.get("targets", ())):
                raise ValueError(f"out-of-body computed dispatch enters {entry:#x}")
        bx_targets = [(row["site"], row["target"]) for row in transfer["bx_dispositions"]
                      if "target" in row and int(row["target"], 0) in body]
        if bx_targets != ([("0x4050", "0x414c")] if entry == 0x414C else []):
            raise ValueError(f"unexpected documented BX entry for {entry:#x}")
    if (read(0x4050, 4) != 0xE12FFF10 or read(0x40FC, 4) != 0x414D
            or literal_target(0x4048, "arm", read(0x4048, 4)) != 0x40FC):
        raise ValueError("startup clock entry pointer changed")

    dispatches = {}
    for row in transfer["other_pc_writes"]:
        site = int(row["site"], 0)
        if site in bodies[0x4B38]:
            if read(site, 2) != int(row["opcode"], 0):
                raise ValueError(f"dispatch instruction changed at {site:#x}")
            dispatches[site] = tuple(sorted({int(a, 0) for a in row["targets"]}))
    if set(dispatches) != {0x4B80, 0x4C30}:
        raise ValueError("capture scalar dispatch set changed")

    # The two divider veneers enter ARM and run a common body. Every raw
    # branch stays within the body, and the only return restores saved R2/R3.
    division = load("integer_runtime_emulation")
    if division["preservation_checked"] != "R2..R11 and SP":
        raise ValueError("divider preservation evidence changed")
    for entry in (0x8574, 0x8584):
        validate_halfwords(entry, (0x4778, 0x46C0))
        if read(entry+4, 4) != 0xE92D000C:
            raise ValueError("divider prologue no longer saves R2/R3")
    arm_entries = set(range(0x8578, 0x8584, 4)) | set(range(0x8588, 0x8678, 4))
    for site in sorted(arm_entries):
        op = read(site, 4)
        successors, kind = arm_edges(site, op)
        if (set(successors)-arm_entries or kind == "direct-call"
                or kind == "LR-return" and site != 0x8674):
            raise ValueError(f"unexpected ARM divider transfer at {site:#x}")
        if site not in (0x8578, 0x8588, 0x8670, 0x8674) and kind == "sequential":
            # Pure data-processing instructions. R13/R14 are untouched
            # until the common saved-register epilogue.
            if op & 0x0C000000 or (op >> 12) & 15 >= 13:
                raise ValueError(f"unexpected ARM divider memory or stack effect at {site:#x}")
    if read(0x8670, 4) != 0xE8BD000C or read(0x8674, 4) != 0xE12FFF1E:
        raise ValueError("divider epilogue no longer restores R2/R3 before return")
    div_contracts = {entry: {"preserved_caller_registers": (2, 3),
                              "preserves_caller_stack": True} for entry in (0x8574, 0x8584)}

    arguments = {}
    for entry in (0x4214, 0x50F0):
        probe = {site: (0,) for callers in FILTER_CALLS.values() for site in callers if site in bodies[entry]}
        context = analyze(raw, bodies[entry], entry, {}, callee_contracts=div_contracts, inspect_registers=probe)
        if context["unsupported_starts"] or context["reachable_starts"] != len(bodies[entry]):
            raise ValueError(f"incomplete caller register propagation at {entry:#x}")
        arguments.update({site: registers[0] for site, registers in context["registers_before"].items()})
    if any(not isinstance(value, int) for value in arguments.values()):
        raise ValueError("could not establish one of the filter base pointers")

    stores = []

    def record(site, entry, kind, details, conditions=()):
        form = store_form("thumb", read(site, 2))
        if not form or "registers" in form or site not in bodies[entry]:
            raise ValueError(f"missing single-store encoding at {site:#x}")
        stores.append({"site": hex(site), "entry": hex(entry), "kind": kind,
                       "form": form, "width": form["width"], **details, "conditions": list(conditions)})

    validate_halfwords(0x41A2, (0x2001, 0x4A0D, 0x4B0F, 0x0081, 0x5053, 0x1C40, 0x281F, 0xDBFA))
    base = literal(0x41A4)
    record(0x41AA, 0x414C, "finite-address-set",
           {"addresses": [hex(base+4*i) for i in range(1, 31)]})

    # Same original body at all three starts. The unsigned loop runs with
    # R3 initially zero, then exits at 31. The last store uses 31 << 2.
    filter_ops = (0xB430, 0x2200, 0x2300, 0x009C, 0x1904, 0x6865,
                  0x6025, 0x1952, 0x1C5B, 0x2B1F, 0xD3F7, 0x009B,
                  0x50C1, 0x1850, 0x0940, 0xBC30, 0xB000, 0x4770)
    for entry, callers in FILTER_CALLS.items():
        validate_halfwords(entry, filter_ops)
        bases = sorted({arguments[site] for site in callers})
        cond = ("Known direct calls with the derived R0 buffer base, ordinary callee register preservation",)
        record(entry+0xC, entry, "finite-address-set",
               {"addresses": [hex(base+4*i) for base in bases for i in range(31)]}, cond)
        record(entry+0x18, entry, "finite-address-set" if len(bases)>1 else "fixed",
               {"addresses": [hex(base+124) for base in bases]}, cond)

    # The score array address uses R6 = entry SP - 36 + R5. The raw
    # compare admits R5 below the observed image-row count; the bound here
    # is conditional on that selector reading one of the three supported rows.
    validate_halfwords(0x46D0, (0xB5F3, 0xB082))
    validate_halfwords(0x46F4, (0x060D, 0x0E2D))
    validate_halfwords(0x46F8, (0x4826, 0x7802, 0x201C, 0x4342, 0x4925,
                               0x5C89, 0x428D, 0xD23E, 0x4669, 0x194E))
    validate_halfwords(0x476C, (0x7030,))
    score_calls = {0x5F04, 0x7140, 0x56FC, 0x7148, 0x7160, 0x5F0C}
    accounts = analyze(raw, bodies[0x46D0], 0x46D0, {}, inspect_registers={0x470A: (13,)})
    if accounts["unsupported_starts"] or accounts["reachable_starts"] != len(bodies[0x46D0]):
        raise ValueError("incomplete score body propagation")
    if {int(row["target"], 0) for row in accounts["callee_obligations"]} != score_calls:
        raise ValueError("score routine has an unexpected callee")
    block = load("soft_float_emulation")
    if (not score_calls <= {int(row["entry"], 0) for row in block["suites"]}
            or "R4..R11 and SP preserved for public calls" not in block["checks"]):
        raise ValueError("missing score-helper execution evidence")
    stack_base = accounts["registers_before"][0x470A][13]
    if stack_base != ("entry_sp", -36):
        raise ValueError("score candidate array stack base changed")
    table = literal(0x4700)
    if literal(0x46F8) != 0x2006E6:
        raise ValueError("score selector pointer changed")
    counts = [read(table+28*i, 1) for i in range(3)]
    if counts != [4, 5, 6]:
        raise ValueError("score table rows changed")
    record(0x476C, 0x46D0, "conditional-stack-offset-set",
           {"entry_sp_offsets": list(range(stack_base[1], stack_base[1]+max(counts)))},
           ("The selector load at 0x46FA returns 0, 1 or 2",
            "Ordinary numeric callees preserve the candidate pointer in R6 and use intact frames"))

    for entry, sites in FIXED_BODY_SITES.items():
        context = analyze(raw, bodies[entry], entry, {},
                          computed_targets=dispatches if entry == 0x4B38 else None,
                          callee_contracts=div_contracts)
        if context["unsupported_starts"] or context["reachable_starts"] != len(bodies[entry]):
            raise ValueError(f"incomplete body propagation at {entry:#x}")
        results = {int(row["site"], 0): row for row in context["stores"]}
        for site in sites:
            row = results[site]
            if row["status"] not in ("fixed", "stack-relative"):
                raise ValueError(f"could not resolve original store at {site:#x}")
            details = {"addresses": [row["address"]]} if row["address"] else {
                "entry_sp_offsets": [row["entry_sp_offset"]]}
            record(site, entry, row["status"], details,
                   ("Normal body entry and SP/R4–R11 call preservation",
                    "ARM division preserves R2/R3 on normal return",
                    *(("Bounded 0x4B80 and 0x4C30 dispatch targets from indirect-transfer audit",)
                      if entry == 0x4B38 else ())))

    before = {row["site"]: row for row in load("thumb_store_provenance")["stores"]}
    inventory = {row["site"]: row for row in load("store_inventory")["stores"]}
    aic_writes = []
    for case in load("aic_vector_installation")["cases"]:
        for phase in case["phases"]:
            aic_writes.extend(row for row in phase["vector_writes"] if row["site"] == "0x41aa")
    if not aic_writes:
        raise ValueError("missing AIC vector store observations")
    for row in stores:
        site = row["site"]
        expected = inventory[site]
        if before[site]["status"] != "unresolved" or expected["form"] != row["form"]:
            raise ValueError(f"baseline store status or opcode differs at {site}")
        observed = {(r["address"], r["size"]) for r in expected["observations"]}
        if site == "0x41aa":
            observed.update((r["address"], 4) for r in aic_writes)
        if any(address not in row.get("addresses", ()) or width != row["width"] for address, width in observed):
            raise ValueError(f"recorded address/width outside the contextual contract at {site}")
        row["observed_distinct_destinations"] = len(observed)

    return {"format": "quadzilla-control-store-context-v1", "raw_sha256": SHA,
            "kind_counts": dict(Counter(row["kind"] for row in stores)),
            "previously_unresolved_sites": sorted((row["site"] for row in stores), key=lambda a: int(a, 0)),
            "filter_call_bases": {hex(site): hex(value) for site, value in sorted(arguments.items())},
            "division_contract_entries": [hex(entry) for entry in sorted(div_contracts)],
            "score_row_counts": counts, "stores": sorted(stores, key=lambda row: int(row["site"], 0)),
            "evidence": [f"audit/data/{name}.json" for name in sorted(evidence)],
            "limits": ["Only documented ordinary entries, returns and indirect dispatch targets are modeled",
                       "Fixed-image code and literals; retained stack and bank/register integrity are conditions",
                       "Vector writes identify addresses, not peripheral behavior or interrupt delivery",
                       "Score bounds need a valid selector at the point of use; configuration restore and other writes remain separate",
                       "Prior observations are bounded independent witnesses, not exhaustive runtime coverage",
                       "No global writer exclusion, asynchronous stability or hardware behavior claim"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print summary as JSON")
    args = parser.parse_args()
    doc = audit(args.image.read_bytes())
    args.output.write_text(json.dumps(doc, indent=2)+"\n", encoding="utf-8")
    summary = {"stores": len(doc["stores"]), "kind_counts": doc["kind_counts"], "output": str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"{summary['stores']} previously unresolved stores: {summary['kind_counts']}. Evidence: {args.output}")


if __name__ == "__main__":
    main()
