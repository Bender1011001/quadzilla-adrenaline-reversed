#!/usr/bin/env python3
"""Compare initialized MCP2515 receive filters with the firmware parser."""
import argparse
import hashlib
import json
from pathlib import Path

from audit_spi_can_commands import ROOT, SHA, decode_identifier, extract

MASK_BASES = (0x20, 0x24)
FILTER_BASES = (0, 4, 8, 0x10, 0x14, 0x18)
CONTROL_REGISTERS = (0x60, 0x70)


def load(name):
    data = json.loads((ROOT / "audit/data" / f"{name}.json").read_bytes())
    if data["raw_sha256"] != SHA:
        raise ValueError(f"image identity differs in {name}")
    return data


def initialized_registers(raw):
    registers = {}
    for row in load("spi_can_command_audit")["initialization"]:
        measured = extract(raw, int(row["pointer"], 0), len(bytes.fromhex(row["command_hex"])))
        if measured["command_hex"] != row["command_hex"]:
            raise ValueError(f"initializer bytes disagree at {row['call_site']}")
        command = bytes.fromhex(row["command_hex"])
        if command[0] != 2:
            continue
        for address, value in enumerate(command[2:], command[1]):
            registers[address] = {"address": hex(address), "value": value,
                                  "call_site": row["call_site"], "image_source": row["image_source"]}
    return registers


def relevant_filters(registers):
    masks = []
    for buffer, base in enumerate(MASK_BASES):
        rows = [registers[base+i] for i in range(4)]
        raw = bytes(row["value"] for row in rows)
        masks.append({"buffer": buffer, "bytes": raw.hex(), "standard_id_mask": (raw[0] << 3) | (raw[1] >> 5),
                      "extended_tail_mask": ((raw[1] & 3) << 16) | (raw[2] << 8) | raw[3],
                      "standard_data_mask": [raw[2], raw[3]], "source": rows[0]})
    filters = []
    for n, base in enumerate(FILTER_BASES):
        buffer = int(n >= 2)
        rows = [registers.get(base+i) for i in range(4)]
        # The implemented masks ignore the omitted tail fields, leaving
        # their actual reset values outside this decode.
        if any(row is None and bound != 0 for row, bound in zip(rows, bytes.fromhex(masks[buffer]["bytes"]), strict=True)):
            raise ValueError("a missing filter byte is required by the mask")
        prefix = bytes(row["value"] for row in rows if row is not None)
        if len(prefix) not in (2, 4) or (len(prefix) == 2 and prefix[1] & 8):
            raise ValueError("unexpected filter initialization width")
        decoded = decode_identifier(prefix.ljust(4, b"\0"))
        filters.append({"filter": n, "buffer": buffer, "bytes_written": prefix.hex(),
                        "unwritten_tail_bytes": 4-len(prefix), "source": rows[0], **decoded})
    return masks, filters


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    registers = initialized_registers(raw)
    controls = [registers[address] for address in CONTROL_REGISTERS]
    masks, filters = relevant_filters(registers)
    if [r["value"] for r in controls] != [0, 0] or [m["bytes"] for m in masks] != ["ffe00000", "00000000"]:
        raise ValueError("reconcile the receive mode or mask controls")
    parser = load("capture_signal_flow")
    receive0 = [row["identifier"] for row in filters if row["buffer"] == 0]
    if set(receive0) != set(parser["rxb0"]["configured_standard_filters"]) or any(r["extended"] for r in filters[:2]):
        raise ValueError("RXB0 filters and the capture report disagree")
    inspected = []
    for row in parser["rxb1_comparisons"]:
        candidates = [f["filter"] for f in filters if f["buffer"] == 1 and f["extended"] == row["extended"]]
        if not candidates:
            raise ValueError(f"an existing parser header requires a different acceptance-mode account: {row['identifier']}")
        inspected.append({"identifier": row["identifier"], "compare": row["compare"],
                          "format_matching_filter_numbers": candidates})
    if [r["extended"] for r in filters[2:]] != [True, True, True, False]:
        raise ValueError("reconcile RXB1 frame format filters")
    commands = load("spi_can_command_audit")["capture_output_templates"]
    template_report = []
    for buffer, clear_pointer in enumerate((0x20068C, 0x200690)):
        tag = f"capture_rx{buffer}"
        template = commands[tag]
        read = extract(raw, int(template["pointer"], 0), len(bytes.fromhex(template["command_hex"])))
        clear = extract(raw, clear_pointer, 4)
        if (read["decoded"]["operation"] != "READ_RX_BUFFER" or read["decoded"]["buffer"] != buffer
            or bytes.fromhex(clear["command_hex"]) != bytes((5, 0x2C, 1 << buffer, 0))):
            raise ValueError(f"unexpected receive or flag-clear opcode for RXB{buffer}")
        template_report.append({"buffer": buffer, "read": read, "explicit_flag_clear": clear})
    return {"format": "quadzilla-mcp2515-receive-filters-v1", "raw_sha256": SHA,
            "controller_assumptions": {
                "scope": "MCP2515-compatible controller receives successful normal initialization writes",
                "datasheet": "https://ww1.microchip.com/downloads/en/DeviceDoc/MCP2515-Family-Data-Sheet-DS20001801K.pdf",
                "sections": ["4.2", "4.4", "4.5", "12.4"],
            },
            "buffer_controls": controls, "masks": masks, "filters": filters,
            "rxb0_standard_data_identifiers": receive0, "rxb0_to_rxb1_rollover_enabled": False,
            "rxb1_software_comparisons": inspected,
            "read_rx_buffer_clears_corresponding_flag_on_cs_high": True,
            "receive_and_explicit_clear_commands": template_report,
            "limits": ["This decodes configured register values and compares normal acceptance rules.",
                       "Filter hit priority, actual buffer occupancy and incoming frame validity still affect delivery.",
                       "No hardware events, injected traffic, receiver behavior or uninitialized filter bytes are inferred."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Receive-filter audit: {error}. Check the exact image and the committed SPI evidence.\n")
    summary = {"filters": len(report["filters"]), "rxb1_software_comparisons": len(report["rxb1_software_comparisons"]),
               "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked {summary['filters']} initialized filters. Evidence: {args.output}")


if __name__ == "__main__":
    main()
