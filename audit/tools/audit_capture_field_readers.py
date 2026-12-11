#!/usr/bin/env python3
"""Trace readers of selected vehicle capture or working setting fields."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_callback_store_contracts import POINTERS, add, analyze
from audit_execution_discovery import accepted_instructions, direct_transfer
from audit_dispatcher_store_context import FRAME_TARGETS
from audit_remaining_literals import literal_target
from audit_store_context_coverage import audit as store_coverage
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
BASE = 0x4000
CAPTURE_POINTERS = range(0x2005C4, 0x2005DD)
FIELDS = {0x2005D9: "intake temperature comparison control", 0x2005DA: "incoming engine-load byte",
          0x2005DB: "boost comparison control", 0x2005DC: "constant from ambient-message header"}
HIDDEN_FIELDS = {0x200AFF: "AID 10 ADC offset", 0x2006F6: "AID 64 working byte",
                 0x2006D1: "AID 80 first byte", 0x2006D2: "AID 80 second byte",
                 0x2006D5: "AID 82 first byte", 0x2006D6: "AID 82 second byte",
                 0x2006DA: "AID 151 first byte", 0x2006DC: "AID 151 halfword low byte",
                 0x2006DD: "AID 151 halfword high byte",
                 0x2006D3: "AID 81 boost defuel first byte", 0x2006D4: "AID 81 boost defuel second byte",
                 0x2006D7: "AID 150 EGT defuel enable", 0x2006D8: "AID 150 target low byte",
                 0x2006D9: "AID 150 target high byte"}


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


def dispatcher_reader_context(raw, load, thumb, dispatches, register_queries):
    evidence = load("audit/data/dispatcher_store_context.json")
    instructions = {at: row for at, row in thumb.items() if 0x601C <= at < 0x6A48}
    registers = {at: query for at, query in register_queries.items() if at in instructions}
    account = analyze(raw, instructions, 0x601C, {}, computed_targets={0x608A: dispatches[0x608A]},
                      frame_transfer_targets=tuple(int(at, 0) for at in evidence["frame_transfer_targets"]),
                      callee_contracts={int(at, 0): contract for at, contract in evidence["callee_contract_assumptions"].items()},
                      finite_joins=True, inspect_registers=registers)
    if (account["unsupported_starts"] or account["reachable_starts"] != len(instructions)
            or len(instructions) != evidence["selected_starts"]):
        raise ValueError("reconcile the ordinary AID dispatcher frame context")
    return account["registers_before"], len(instructions)


def reader_contexts(raw, root, *, with_dispatcher=False):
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
                       frame_transfer_targets=FRAME_TARGETS,
                       finite_joins=True, inspect_registers=register_queries)
    if analyzed["unsupported_starts"] or analyzed["reachable_starts"] != len(thumb):
        raise ValueError("reconcile new Thumb flow obligations before interpreting the read counts")
    scoped, dispatcher_starts = ({}, 0)
    if with_dispatcher:
        scoped, dispatcher_starts = dispatcher_reader_context(raw, load, thumb, dispatches, register_queries)
    return (all_instructions, len(thumb), len(roots), reads, analyzed["registers_before"], scoped, dispatcher_starts)


def audit(raw, root=ROOT, *, hidden_settings=False):
    all_instructions, thumb_starts, root_count, reads, broad, scoped, dispatcher_starts = reader_contexts(
        raw, root, with_dispatcher=hidden_settings)
    fields = HIDDEN_FIELDS if hidden_settings else FIELDS
    by_field = {a: {"address": hex(a), "role": role, "known_read_sites": [],
                    "scoped_store_sites": [], "exact_aid_pointers": []} for a, role in fields.items()}
    if hidden_settings:
        for output in by_field.values():
            output["additional_ordinary_dispatcher_reads"] = []
    counts = Counter()
    still_unknown = []
    for at, (base, immediate, reg, width, kind) in reads.items():
        state = broad[at]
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
            if at in scoped:
                state = scoped[at]
                local_address = add(state[base], immediate if reg is None else state[reg])
                if isinstance(local_address, int):
                    for target, output in by_field.items():
                        if local_address <= target < local_address + width:
                            output["additional_ordinary_dispatcher_reads"].append(
                                {"site": hex(at), "address": hex(local_address), "width": width})
            continue
        for target, output in by_field.items():
            overlap = [hex(a) for a in starts if a <= target < a + width]
            if overlap:
                output["known_read_sites"].append({"site": hex(at), "possible_addresses": overlap, "width": width})

    aid_data = json.loads((root / "audit/data/aid_validation_dispatch.json").read_bytes())
    if aid_data["raw_sha256"] != SHA:
        raise ValueError("AID table source hash mismatch")
    aid_rows = aid_data["rows"]
    for target, output in by_field.items():
        store_evidence = store_coverage(root, target, 1)
        output["scoped_store_sites"] = [r["site"] for r in store_evidence["overlap_candidates_under_recorded_contexts"]]
        output["exact_aid_pointers"] = [{"aid": r["aid"], "table": table}
                                        for r in aid_rows if r["pointer_slot_in_bounds"]
                                        for table in ("staging_pointer", "response_pointer") if int(r[table], 0) == target]

    literal_count, matching_literals = 0, []
    pointers = fields if hidden_settings else CAPTURE_POINTERS
    for at, (isa, _, _) in all_instructions.items():
        width = 2 if isa == "thumb" else 4
        target = literal_target(at, isa, int.from_bytes(raw[at - BASE:at - BASE + width], "little"))
        if target is not None and BASE <= target <= 0xBCFC:
            literal_count += 1
            value = int.from_bytes(raw[target - BASE:target - BASE + 4], "little")
            if value in pointers:
                matching_literals.append({"site": hex(at), "source": hex(target), "value": hex(value)})
    report = {"format": "quadzilla-capture-field-readers-v1", "raw_sha256": SHA,
            "accepted_source_starts": len(all_instructions), "thumb_starts": thumb_starts, "thumb_roots": root_count,
            "modeled_thumb_data_reads": sum(counts.values()), "thumb_read_counts": dict(counts),
            "decoded_pc_relative_word_loads": literal_count,
            "loaded_field_literals" if hidden_settings else "loaded_capture_literals": matching_literals,
            "fields": list(by_field.values()), "unresolved_thumb_reads": still_unknown,
            "limits": ["The Thumb address pass merges entry-local paths and uses known register and frame contracts.",
                       "Unresolved pointer-derived reads stay open. The ARM pass here only inventories PC-relative word loads.",
                       "Exact AID pointer matches do not exclude neighboring targets, DMA, context changes or memory remap."]}
    if hidden_settings:
        report.update(format="quadzilla-hidden-setting-readers-v1", ordinary_dispatcher_starts=dispatcher_starts)
        calls = []
        for at, (isa, width, _) in sorted(all_instructions.items()):
            edge = direct_transfer(at, isa, raw[at - BASE:at - BASE + width])
            if edge and edge[1] == 0x8530:
                calls.append({"site": hex(at), "transfer": edge[0]})
        report["byte_copy_direct_calls"] = calls
        report["limits"].append("Additional dispatcher reads use the recorded 0x601C parent frame and callee contracts only.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--hidden-settings", action="store_true", help="trace unlisted settings and neighboring defuel fields")
    parser.add_argument("--json", action="store_true", help="print a compact result as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes(), hidden_settings=args.hidden_settings)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Field readers: {error}. Check the exact image and committed evidence.\n")
    summary = {"modeled_thumb_data_reads": report["modeled_thumb_data_reads"], "counts": report["thumb_read_counts"],
               "known_reads_by_field": {f["address"]: len(f["known_read_sites"]) for f in report["fields"]},
               "output": str(args.output)}
    if args.hidden_settings:
        summary["additional_dispatcher_reads"] = sum(len(f["additional_ordinary_dispatcher_reads"]) for f in report["fields"])
    print(json.dumps(summary) if args.json else f"Checked {summary['modeled_thumb_data_reads']} Thumb data reads. Evidence: {args.output}")


if __name__ == "__main__":
    main()
