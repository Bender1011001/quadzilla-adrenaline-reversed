#!/usr/bin/env python3
"""Bind nearby vehicle capture bytes to supported firmware reader contexts."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_callback_store_contracts import POINTERS, add, analyze
from audit_execution_discovery import accepted_instructions
from audit_remaining_literals import literal_target
from audit_store_context_coverage import audit as store_coverage
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
BASE = 0x4000
CAPTURE_POINTERS = range(0x2005C4, 0x2005DD)
FIELDS = {0x2005D9: "intake temperature comparison control", 0x2005DA: "incoming engine-load byte",
          0x2005DB: "boost comparison control", 0x2005DC: "constant from ambient-message header"}


def thumb_read(op):
    """Return base, immediate displacement, offset register, width and form."""
    group = op & 0xF000
    if group in (0x6000, 0x7000, 0x8000) and op & 0x800:
        width = {0x6000: 4, 0x7000: 1, 0x8000: 2}[group]
        return (op >> 3) & 7, ((op >> 6) & 31) * width, None, width, "immediate"
    kind = (op >> 9) & 7
    if group == 0x5000 and kind >= 3:
        width = {3: 1, 4: 4, 5: 2, 6: 1, 7: 2}[kind]
        return (op >> 3) & 7, 0, (op >> 6) & 7, width, "register"
    if op & 0xF800 == 0x9800:
        return 13, (op & 255) * 4, None, 4, "sp_relative"
    if op & 0xF800 == 0xC800:
        return (op >> 8) & 7, 0, None, (op & 255).bit_count() * 4, "ldmia"
    if op & 0xFE00 == 0xBC00:
        count = (op & 255).bit_count() + bool(op & 0x100)
        return 13, 0, None, count * 4, "pop"
    return None


def audit(raw, root=ROOT):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")

    def load(relative):
        data = json.loads((root / relative).read_bytes())
        if data["raw_sha256"] != SHA:
            raise ValueError(f"source hash mismatch in {relative}")
        return data

    all_instructions, _ = accepted_instructions(load)
    thumb = {at: {"length": length, "text": text} for at, (isa, length, text) in all_instructions.items() if isa == "thumb"}
    manifest = load("audit/data/reviewed_instruction_ranges.json")
    catalog = load("audit/data/execution_entry_catalog.json")
    supplemental = load("audit/data/entry_adjudications.json")
    roots = ({int(row["entry"], 0) for row in catalog["entries"] + manifest["ranges"]} |
             {int(row["start"], 0) for row in supplemental["entries"]}) & thumb.keys()
    first, *others = sorted(roots)
    provenance = load("audit/data/indirect_transfer_provenance.json")
    dispatches = {int(row["site"], 0): tuple(sorted({int(a, 0) for a in row["targets"]}))
                  for row in provenance["other_pc_writes"] if "targets" in row}

    def scalar(at, width):
        return int.from_bytes(raw[at - BASE:at - BASE + width], "little")

    reads = {at: form for at in thumb if (form := thumb_read(scalar(at, 2))) is not None}
    register_queries = {at: [base] if reg is None else [base, reg] for at, (base, _, reg, _, _) in reads.items()}
    analyzed = analyze(raw, thumb, first, POINTERS, others, allow_external_edges=True, computed_targets=dispatches,
                       frame_transfer_targets=(0x6042, 0x6048, 0x604C, 0x604E),
                       finite_joins=True, inspect_registers=register_queries)
    by_field = {a: {"address": hex(a), "role": role, "known_read_sites": [],
                    "scoped_store_sites": [], "exact_aid_pointers": []} for a, role in FIELDS.items()}
    counts = Counter()
    still_unknown = []
    for at, (base, immediate, reg, width, kind) in reads.items():
        state = analyzed["registers_before"][at]
        address = add(state[base], immediate if reg is None else state[reg])
        if isinstance(address, int):
            counts["fixed"] += 1
            starts = (address,)
        elif isinstance(address, frozenset):
            counts["finite"] += 1
            starts = sorted(address)
        elif isinstance(address, tuple):
            counts["stack_relative"] += 1
            continue
        else:
            counts["unresolved"] += 1
            still_unknown.append({"site": hex(at), "form": kind})
            continue
        for target, output in by_field.items():
            overlap = [hex(a) for a in starts if a <= target < a + width]
            if overlap:
                output["known_read_sites"].append({"site": hex(at), "possible_addresses": overlap, "width": width})

    aid_rows = load("audit/data/aid_validation_dispatch.json")["rows"]
    for target, output in by_field.items():
        store_evidence = store_coverage(root, target, 1)
        output["scoped_store_sites"] = [r["site"] for r in store_evidence["overlap_candidates_under_recorded_contexts"]]
        output["exact_aid_pointers"] = [{"aid": r["aid"], "table": table}
                                        for r in aid_rows if r["pointer_slot_in_bounds"]
                                        for table in ("staging_pointer", "response_pointer") if int(r[table], 0) == target]

    literal_count, capture_literals = 0, []
    for at, (isa, _, _) in all_instructions.items():
        target = literal_target(at, isa, scalar(at, 2 if isa == "thumb" else 4))
        if target is not None and BASE <= target <= 0xBCFC:
            literal_count += 1
            value = scalar(target, 4)
            if value in CAPTURE_POINTERS:
                capture_literals.append({"site": hex(at), "source": hex(target), "value": hex(value)})
    if analyzed["unsupported_starts"] or analyzed["reachable_starts"] != len(thumb):
        raise ValueError("reconcile new Thumb flow obligations before interpreting the read counts")
    return {"format": "quadzilla-capture-field-readers-v1", "raw_sha256": SHA,
            "accepted_source_starts": len(all_instructions), "thumb_starts": len(thumb), "thumb_roots": len(roots),
            "modeled_thumb_data_reads": sum(counts.values()), "thumb_read_counts": dict(counts),
            "decoded_pc_relative_word_loads": literal_count, "loaded_capture_literals": capture_literals,
            "fields": list(by_field.values()), "unresolved_thumb_reads": still_unknown,
            "limits": ["The Thumb address pass merges entry-local paths and uses known register and frame contracts.",
                       "Unresolved pointer-derived reads stay open. The ARM pass here only inventories PC-relative word loads.",
                       "Exact AID pointer matches do not exclude neighboring targets, DMA, context changes or memory remap."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print a compact result as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Capture field readers: {error}. Check the exact image and committed evidence.\n")
    summary = {"modeled_thumb_data_reads": report["modeled_thumb_data_reads"], "counts": report["thumb_read_counts"],
               "known_reads_by_field": {f["address"]: len(f["known_read_sites"]) for f in report["fields"]},
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked {summary['modeled_thumb_data_reads']} Thumb data reads. Evidence: {args.output}")


if __name__ == "__main__":
    main()
