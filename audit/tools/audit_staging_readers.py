#!/usr/bin/env python3
"""Find scoped reads that overlap the in-table AID staging footprint."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_callback_store_contracts import add
from audit_capture_field_readers import BASE, ROOT, SHA, literal_target, reader_contexts


def audit(raw, root=ROOT):
    instructions, _, _, reads, broad, dispatcher, dispatcher_starts = reader_contexts(raw, root, with_dispatcher=True)
    footprint = json.loads((root / "audit/data/generic_writer_footprints.json").read_bytes())
    if footprint["raw_sha256"] != SHA:
        raise ValueError("staging footprint image hash differs from the reader evidence")
    ranges = [(int(r["start"], 0), int(r["end_exclusive"], 0)) for r in footprint["in_bounds_union"]]

    def overlap(address, width):
        return any(address < hi and lo < address + width for lo, hi in ranges)

    def scan(context):
        counts, matching, unresolved = Counter(), [], []
        for at, registers in sorted(context.items()):
            base, displacement, reg, width, kind = reads[at]
            address = add(registers[base], displacement if reg is None else registers[reg])
            if isinstance(address, int):
                starts = [address]
                counts["fixed"] += 1
            elif isinstance(address, frozenset):
                starts = sorted(address)
                counts["finite"] += 1
            elif isinstance(address, tuple):
                counts["stack_relative"] += 1
                continue
            else:
                counts["unresolved"] += 1
                unresolved.append({"site": hex(at), "form": kind})
                continue
            addresses = [hex(start) for start in starts if overlap(start, width)]
            if addresses:
                matching.append({"site": hex(at), "matching_addresses": addresses, "width": width})
        return {"counts": dict(counts), "matching_reads": matching, "unresolved": unresolved}

    def scalar(at, width):
        return int.from_bytes(raw[at - BASE:at - BASE + width], "little")

    broad_result, ordinary_result = scan(broad), scan(dispatcher)
    outside_literals = []
    for at, (isa, _, _) in sorted(instructions.items()):
        if 0x601C <= at < 0x6A48:
            continue
        target = literal_target(at, isa, scalar(at, 2 if isa == "thumb" else 4))
        if target is not None and BASE <= target <= 0xBCFC and overlap(scalar(target, 4), 1):
            outside_literals.append({"site": hex(at), "isa": isa, "source": hex(target), "value": hex(scalar(target, 4))})

    # The ARM status path is separately proved to have a single entry into its four instructions.
    status_sites = (0x8958, 0x895C, 0x8960, 0x8964, 0x896C)
    expected = [0xE59F200C, 0xE5D2C000, 0xE38CC001, 0xE5C2C000, 0x200AF8]
    if [scalar(at, 4) for at in status_sites] != expected or not overlap(expected[-1], 1):
        raise ValueError("reconcile the ARM numeric status reader before reporting it")
    dispatch = json.loads((root / "audit/data/aid_validation_dispatch.json").read_bytes())
    row = dispatch["rows"][188]
    if dispatch["raw_sha256"] != SHA or row["aid"] != 188 or int(row["response_pointer"], 0) != 0x200AF4:
        raise ValueError("reconcile the AID 188 response slot inside the staging footprint")
    date_constant = scalar(0x73D8, 4)
    if (scalar(0x73D4, 2) != 0x4800 or date_constant != 20180802
            or [scalar(at, 2) for at in (0x7858, 0x785C, 0x7860, 0x7864)] != [0x7008, 0x704A, 0x708A, 0x70C8]):
        raise ValueError("reconcile the startup constant and four build-date stores")
    index, table = (0x607C, 0x6088)
    if [scalar(at, 2) for at in (0x607A, index, 0x6084, 0x6086, table)] != [0xAF03, 0x5CFB, 0xA701, 0x005B, 0x5EFF]:
        raise ValueError("reconcile the two dispatcher index loads")
    table_base = ((0x6084 + 4) & ~3) + 4
    external_thumb = [r for r in broad_result["matching_reads"] if int(r["site"], 0) not in dispatcher]
    return {"format": "quadzilla-ordinary-staging-readers-v1", "raw_sha256": SHA,
            "footprint": footprint["in_bounds_union"], "footprint_bytes": sum(hi - lo for lo, hi in ranges),
            "thumb_read_sites": len(reads), "dispatcher_starts": dispatcher_starts,
            "broad_thumb": broad_result, "ordinary_dispatcher": ordinary_result,
            "broad_thumb_matches_outside_dispatcher": external_thumb,
            "pc_relative_address_seeds_outside_dispatcher": outside_literals,
            "dispatcher_index_contexts": [
                {"site": hex(index), "base": "0x601c current SP + 0xc", "index_range": [0, 13], "role": "admitted AID list"},
                {"site": hex(table), "start": hex(table_base), "end_exclusive": hex(table_base + 2 * 218), "role": "handler offset table"},
            ],
            "response_slot_inside_footprint": {"aid": 188, "start": "0x200af4", "width": 4, "response_reader": "0x7d80",
                                               "startup_value": date_constant, "startup_value_hex": hex(date_constant)},
            "confirmed_arm_numeric_status_read": {"site": "0x895c", "address": "0x200af8", "width": 1},
            "limits": ["Compare addresses with the in-table footprint from the existing staging writer scope.",
                       "Thumb address propagation uses merged entry-local states and the separate ordinary AID dispatcher frame.",
                       "Pointer-derived contexts left unresolved are open. Only the selected numeric status load is traced in ARM.",
                       "Alternate entries, physical aliases, DMA, and runtime interleavings are outside the scan."]}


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
        parser.exit(1, f"Staging readers: {error}. Check the exact image and committed evidence.\n")
    summary = {"footprint_bytes": report["footprint_bytes"], "thumb_read_sites": report["thumb_read_sites"],
               "ordinary_dispatcher_matches": len(report["ordinary_dispatcher"]["matching_reads"]),
               "other_broad_thumb_matches": len(report["broad_thumb_matches_outside_dispatcher"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Traced reads overlapping {report['footprint_bytes']} staging bytes. Evidence: {args.output}")


if __name__ == "__main__":
    main()
