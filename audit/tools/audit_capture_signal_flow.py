#!/usr/bin/env python3
"""Join original CAN capture, iQuad response and TXB2 evidence for V2.8.4HF."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from audit_execution_discovery import direct_transfer
from audit_remaining_literals import literal_target
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from diff_profiles import extract_aids
from mcp2515_protocol import decode_command, decode_identifier
from model_aid_ingest import fixed_width

CAPTURE = 0x2005C4
IMAGE_BASE = 0x4000
INITIALIZED_SOURCE = 0x96E8
SRAM_BASE = 0x200000
PROFILE = "vehicles/vehicle_v2_dodge9802.json"

# Offset within the initialized capture state, comparison start, and field-store
# paths already checked by the original-byte parser campaign.
PATTERNS = (
    (0x6C, 0x5B02, (0x5B22, 0x5B26)),
    (0x78, 0x5B2A, (0x5B64,)),
    (0x68, 0x5B68, (0x5B86,)),
    (0x70, 0x5B8A, (0x5BAC,)),
    (0x74, 0x5BB0, (0x5BCC,)),
    (0x44, 0x5BD0, (0x5BF6,)),
    (0x80, 0x5BFA, (0x5C0E,)),
    (0x7C, 0x5C12, (0x5C40, 0x5C4E)),
    (0x84, 0x5C52, (0x5C6A,)),
)

# AID, capture producer(s), first response store, source literal when used.
SIGNALS = (
    (1, (0x5C40,), 0x5448, None),
    (3, (0x5BF6,), 0x558C, 0x5580),
    (4, (0x5C4E,), 0x55A4, 0x55A0),
    (5, (0x5B22,), 0x559C, 0x5598),
    (6, (0x5BCC,), 0x557E, 0x556A),
    (7, (0x5ACA,), 0x5428, None),
    (8, (0x5B64,), 0x5594, 0x558E),
    (12, (0x5BAC,), 0x5562, 0x5556),
    (78, (0x5AE6,), 0x5550, 0x554A),
    (84, (0x5B86,), 0x5544, 0x553C),
    (148, (0x5ACA,), 0x541C, None),
    (149, (0x5AD4,), 0x5432, None),
)
OUTPUT_STORES = (0x5D9E, 0x5DA2, 0x5DA6, 0x5DAA, 0x5DBA, 0x5DBC, 0x5DC0, 0x5DC4)


def fields(identifier):
    """Extract J1939-style fields without assigning a protocol to a matching ID."""
    pf, ps = (identifier >> 16) & 255, (identifier >> 8) & 255
    return {"priority": identifier >> 26, "extended_data_page": (identifier >> 25) & 1,
            "data_page": (identifier >> 24) & 1,
            "pdu_format": hex(pf), "pdu_specific": hex(ps),
            "source_address": hex(identifier & 255),
            "destination_address": hex(ps) if pf < 240 else None,
            "pgn": hex((identifier >> 8) & (0x3FF00 if pf < 240 else 0x3FFFF))}


def audit(raw, root=ROOT):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")

    used = []

    def load(name):
        path = root / "audit/data" / f"{name}.json"
        doc = json.loads(path.read_bytes())
        if doc["raw_sha256"] != SHA:
            raise ValueError(f"image identity mismatch in {path.name}")
        used.append(path.name)
        return doc

    def data(address, length):
        if not IMAGE_BASE <= address <= IMAGE_BASE + len(raw) - length:
            raise ValueError(f"outside image: {address:#x}")
        return raw[address-IMAGE_BASE:address-IMAGE_BASE+length]

    def word(address):
        return int.from_bytes(data(address, 4), "little")

    def literal(site):
        address = literal_target(site, "thumb", int.from_bytes(data(site, 2), "little"))
        if address is None:
            raise ValueError(f"missing literal load at {site:#x}")
        return word(address)

    if literal(0x59EE) != CAPTURE or literal(0x5A10) != 0x200AB4 or literal(0x5D9C) != 0x2006C0:
        raise ValueError("capture or output base literal changed")
    if (word(0x96C4), word(0x96C8), word(0x96CC)) != (0x8A0, SRAM_BASE, INITIALIZED_SOURCE):
        raise ValueError("initialized-data descriptor changed")
    stores = {int(row["site"], 0): row for row in load("store_inventory")["stores"]}

    def raw_store(site):
        form = store_form("thumb", int.from_bytes(data(site, 2), "little"))
        if form is None or form != stores[site]["form"]:
            raise ValueError(f"store encoding mismatch at {site:#x}")
        return form

    def capture_store(site):
        form = raw_store(site)
        if form["base"] != 4:
            raise ValueError(f"capture store base changed at {site:#x}")
        return {"site": hex(site), "address": hex(CAPTURE+form["offset"]), "width": form["width"]}

    commands = load("spi_can_command_audit")
    observed = load("capture_parser_emulation")
    sweeps = {int(row["pattern_offset"], 0): row for row in observed["sweeps"]}
    comparisons = []
    for offset, compare, sites in PATTERNS:
        # LDR base was checked above. MOVS R2,#N, MOVS R1,R4, ADDS R1,#offset,
        # ADDS R0,R5,#1 supply the match length and two pointers.
        width = 2 if offset == 0x44 else 4
        if data(compare, 8) != bytes((width, 0x22, 0x21, 0, offset, 0x31, 0x68, 0x1C)):
            raise ValueError(f"parser compare operands changed at {compare:#x}")
        if direct_transfer(compare+8, "thumb", data(compare+8, 4)) != ("BL", 0x8504, 14):
            raise ValueError(f"parser compare call changed at {compare+8:#x}")
        source = INITIALIZED_SOURCE + CAPTURE-SRAM_BASE+offset
        header = data(source, width)
        if header.hex() != sweeps[offset]["header"]:
            raise ValueError(f"parser header differs from existing campaign at {compare:#x}")
        frame = decode_identifier(header.ljust(4, b"\0"))
        if width == 2 and frame["extended"]:
            raise ValueError("two-byte comparison no longer has a standard SID prefix")
        outputs = [capture_store(site) for site in sites]
        previous = {(row["site"], hex(CAPTURE+int(row["offset"], 0)), row["size"])
                    for case in observed["cases"] if case["name"] == f"pattern_{offset:x}"
                    for row in case["writes"] if int(row["site"], 0) in sites}
        if previous != {(row["site"], row["address"], row["width"]) for row in outputs}:
            raise ValueError(f"recorded store witnesses differ at {compare:#x}")
        identity = fields(int(frame["identifier"], 0)) if frame["extended"] else None
        comparisons.append({"compare": hex(compare), "image_header": hex(source),
                            "compared_identifier_bytes": width, **frame, "identifier_fields": identity,
                            "stores": outputs})

    requests = []
    for row in commands["request_records"]:
        frame = row["decoded"]["frame"]
        request = fields(int(frame["identifier"], 0))
        command = data(int(row["image_source"], 0), 9)
        payload = command[6:]
        if (decode_command(command) != row["decoded"] or request["pgn"] != "0xea00"
                or not frame["extended"] or frame["dlc"] != 3):
            raise ValueError("request evidence differs from image")
        pgn = hex(int.from_bytes(payload, "little"))
        matches = [item for item in comparisons if item["identifier_fields"]
                   and not item["identifier_fields"]["extended_data_page"]
                   and item["identifier_fields"]["pgn"] == pgn
                   and item["identifier_fields"]["source_address"] == request["destination_address"]]
        if len(matches) != 1:
            raise ValueError(f"expected one matching parser comparison for PGN {pgn}")
        requests.append({"table_record": row["image_source"], "request_identifier": frame["identifier"],
                         "request_fields": request, "requested_pgn": pgn,
                         "parser_identifier": matches[0]["identifier"]})

    rxb0 = [capture_store(site) for site in (0x5ACA, 0x5AD4, 0x5AE6)]
    seen = {(w["site"], hex(CAPTURE+int(w["offset"], 0)), w["size"])
            for case in observed["cases"] if case["name"] == "rx0_words" for w in case["writes"]}
    if any((r["site"], r["address"], r["width"]) not in seen for r in rxb0):
        raise ValueError("missing independent RXB0 store observation")
    init = {int(row["decoded"]["register_start"], 0): row for row in commands["initialization"]
            if row["decoded"]["operation"] == "WRITE"}

    def initialized_write(register, count):
        d = init[register]
        code = data(int(d["image_source"], 0), count+2)
        if code[:2] != bytes((2, register)) or code[2:].hex() != d["decoded"]["write_data"]:
            raise ValueError(f"controller initializer changed at register {register:#x}")
        return code[2:]

    mask = initialized_write(0x20, 4)
    rx0_control = initialized_write(0x60, 1)[0]
    rx0_filters = [decode_identifier(initialized_write(r, 2)+b"\0\0") for r in (0, 4)]
    if rx0_control != 0 or mask != bytes.fromhex("ffe00000") or any(f["extended"] for f in rx0_filters):
        raise ValueError("RXB0 filter interpretation requires standard full SID compares and no rollover")
    tx2_init = next(row for row in commands["initialization"] if row["call_site"] == "0x592a")
    tx2_header = data(int(tx2_init["image_source"], 0), 3)
    if decode_command(tx2_header) != tx2_init["decoded"] or tx2_header[0] != 0x44:
        raise ValueError("TXB2 identifier load changed")
    tx2 = decode_identifier(tx2_header[1:]+b"\0\0")
    tx2_dlc = initialized_write(0x55, 1)[0] & 15
    request_control = initialized_write(0x0D, 1)[0]
    interrupts = initialized_write(0x2B, 1)[0]
    if tx2["extended"] or tx2["identifier"] != "0x100" or tx2_dlc != 8:
        raise ValueError("TXB2 frame configuration changed")
    for offset, site in enumerate(OUTPUT_STORES, start=1):
        form = raw_store(site)
        if (form["base"], form["offset"], form["width"]) != (1, offset, 1):
            raise ValueError(f"TXB2 data slot mapping changed at {site:#x}")

    profile = extract_aids(json.loads((root/PROFILE).read_text(encoding="utf-8-sig")))
    aid_evidence = {row["aid"]: row["table2"] for row in load("aid_table_audit")["rows"]}
    responses = load("control_response_emulation")
    response_stores = {(row["site"], row["address"], row["size"])
                       for example in responses["examples"] for row in example["response_stores"]}
    links = []
    for aid, producers, response, load_site in SIGNALS:
        table_slot = 0xAD18 + 4 * aid
        address = word(table_slot)
        resolved = aid_evidence[aid]
        if resolved != {"lookup_address": hex(table_slot), "pointer": hex(address)}:
            raise ValueError(f"response table mismatch for AID {aid}")
        capture_sources = [capture_store(site) for site in producers]
        if load_site and literal(load_site) != int(capture_sources[0]["address"], 0):
            raise ValueError(f"source literal mismatch for AID {aid}")
        width = fixed_width(aid)
        for offset in range(width):
            site = response + 4 * offset
            form = raw_store(site)
            if form["width"] != 1 or (hex(site), hex(address+offset), 1) not in response_stores:
                raise ValueError(f"response store witness mismatch for AID {aid} at {site:#x}")
        fields_from_profile = {key: profile[aid][key] for key in ("name", "unit", "multiplyFactor", "offset")}
        links.append({"aid": aid, "profile": fields_from_profile, "table_slot": hex(table_slot),
                      "response": hex(address), "width": width,
                      "response_store_sites": [hex(response+4*i) for i in range(width)],
                      "capture_dependencies": capture_sources,
                      "literal_source_use": hex(load_site) if load_site else None})

    return {"format": "quadzilla-capture-signal-flow-v1", "raw_sha256": SHA, "profile": PROFILE,
            "requests": requests, "rxb1_comparisons": comparisons,
            "rxb0": {"configured_standard_filters": [row["identifier"] for row in rx0_filters],
                     "identifier_available_to_data_only_parser": False, "stores": rxb0},
            "txb2": {"identifier": tx2["identifier"], "dlc": tx2_dlc, "hardware_rts_enabled": bool(request_control & 4),
                     "transmit_interrupt_enabled": bool(interrupts & 0x10),
                     "data_store_sites": [hex(site) for site in OUTPUT_STORES]},
            "response_links": links, "evidence": sorted(used),
            "limits": ["Image comparators and configured filters are distinct from a captured message",
                       "RXB0 data-only read does not identify which matching frame supplied the bytes",
                       "Profile labels and scaling are declared display values",
                       "No installed sender, live transmission or physical pump behavior inferred"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Capture signal flow: {error}. Check the image and committed audit files.\n")
    summary = {"request_pgns": len(report["requests"]), "rxb1_comparisons": len(report["rxb1_comparisons"]),
               "aid_response_links": len(report["response_links"]), "output": str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"{summary['request_pgns']} request PGNs, {summary['rxb1_comparisons']} RXB1 comparisons, "
              f"{summary['aid_response_links']} AID response links. Evidence: {args.output}")


if __name__ == "__main__":
    main()
