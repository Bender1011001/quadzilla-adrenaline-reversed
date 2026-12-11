#!/usr/bin/env python3
"""Trace configuration restore, RAM changes and the PA28 dispatcher path."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys

from audit_execution_discovery import accepted_instructions
from audit_remaining_literals import literal_target
from audit_store_context_coverage import audit as store_coverage
from emulate_startup_table_lifetime import prepare_startup_case, SHA

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from x2com_crc import add_crc

CONFIG = 0x2006CC
SAVED = 0x10FF00
CONFIG_SIZE = 44
CHANGED = 0x200AC4
PIO_STATUS = 0xFFFFF43C
DISPATCH = 0x78E4
STOP_ITEMS = {0x7930: "before_change_test", 0x7934: "after_change_test", 0x78C4: "after_pio_reinit"}
STAGES = ("first_dispatch", "after_control", "after_pin_high", "after_pin_low_reinit", "after_resumed_cycle")


def static_evidence(raw):
    def load(path):
        data = json.loads((ROOT / path).read_bytes())
        if data["raw_sha256"] != SHA:
            raise ValueError(f"image identity differs in {path}")
        return data

    def value(address, width):
        return int.from_bytes(raw[address - 0x4000:address - 0x4000 + width], "little")

    instructions, _ = accepted_instructions(load)
    literals = []
    constants = (0x10FD00, 0x10FE00, SAVED, CHANGED, 0xFFFFFF60, 0xFFFFFF64)
    for site, (isa, _, _) in instructions.items():
        target = literal_target(site, isa, value(site, 2 if isa == "thumb" else 4))
        if target is not None and 0x4000 <= target <= 0xBCFC:
            constant = value(target, 4)
            if constant in constants:
                literals.append({"site": hex(site), "literal": hex(target), "value": hex(constant)})
    expected_literals = [
        (0x5F16, 0x5F30, SAVED), (0x6036, 0x63AC, CHANGED),
        (0x73CC, 0x73D0, 0x10FD00), (0x73DC, 0x73E0, 0x10FE00),
        (0x792A, 0x7AA8, CHANGED),
    ]
    if literals != [{"site": hex(a), "literal": hex(b), "value": hex(c)} for a, b, c in expected_literals]:
        raise ValueError("reconcile new configuration or flash literals")
    discovery = load("audit/data/execution_discovery_audit.json")
    entries = (0x5F14, 0x6B20, 0x73CC, 0x73DC, 0xB124, 0xB18C)
    calls = [row for row in discovery["direct_transfers"] if int(row["source_target"], 0) in entries]
    expected_calls = (0x6B36, 0x7422, 0x77D2, 0x77D6, 0x77E4, 0x77EC)
    if [int(row["site"], 0) for row in calls] != list(expected_calls):
        raise ValueError("reconcile new restore or flash-helper references")
    indirect = load("audit/data/indirect_transfer_provenance.json")
    if any(row.get("target", "").lower() in ("0x6b20", "0x200c94", "0x200cfc")
           for row in indirect["bx_dispositions"]):
        raise ValueError("reconcile a resolved indirect reference to a flash helper")
    flag_stores = store_coverage(target=CHANGED, width=1)
    return {"decoded_instruction_starts": len(instructions), "exact_literal_uses": literals,
            "direct_references": [{k: row[k] for k in ("site", "target", "source_target")} for row in calls],
            "change_flag_candidate_writers": [row["site"] for row in flag_stores["overlap_candidates_under_recorded_contexts"]],
            "unresolved_store_contexts": flag_stores["no_contextual_global_bound"]}


def run_case(raw, accepted, changed):
    import unicorn

    cpu, arm, _, _ = prepare_startup_case(
        raw, {"vector_match": True, "config_accepted": accepted, "pin17": 0, "spi_ready": True}
    )
    saved = bytearray(cpu.mem_read(SAVED, CONFIG_SIZE))
    saved[1], saved[3], saved[4] = 2, 0, 150
    cpu.mem_write(SAVED, bytes(saved))
    cpu.mem_protect(0x10F000, 0x1000, unicorn.UC_PROT_READ)
    stages, decisions, flags, flash, admissions, reloads = [], [], [], [], [], []
    releases = 0

    def get(address, width=1):
        return int.from_bytes(cpu.mem_read(address, width), "little")

    def put(address, data, width=1):
        cpu.mem_write(address, data.to_bytes(width, "little"))

    def snapshot():
        return {"flag": get(CHANGED), "selector": get(CONFIG + 1),
                "warmup": [get(CONFIG + 3), get(CONFIG + 4)], "state": get(0x200790)}

    def code(_, address, size, user):
        nonlocal releases
        if address == 0x7836 and not releases:
            put(0x200718, 1)
            releases += 1
        if address == 0x5F14:
            reloads.append({"site": hex(address), "before_dispatcher": not stages})
        if address == 0x6028:
            admissions.append(cpu.reg_read(arm.UC_ARM_REG_R0))
        if address in STOP_ITEMS:
            decisions.append({"site": hex(address), "label": STOP_ITEMS[address], **snapshot()})
        if address != DISPATCH:
            return
        index = len(stages)
        stages.append({"name": STAGES[index], **snapshot()})
        if index == 0 and changed:
            # Valid, ordinary AID 9 and AID 154 values in the completed USART buffer.
            destination = get(0x2007E8, 4)
            if destination != 0x2007F0:
                raise ValueError(f"unexpected initial receive buffer {destination:#x}")
            cpu.mem_write(destination, add_crc(bytes((0x17, 9, 5, 154, 1, 160, 0))))
            put(0x200AFD, 1)
        if index == 1:
            put(PIO_STATUS, 0x10000818, 4)
        if index == 2:
            put(PIO_STATUS, 0x818, 4)
        if index == len(STAGES) - 1:
            cpu.emu_stop()

    def read(_, access, address, size, value, user):
        if address == 0xFFFC0000:
            put(address, 0, 4)

    def write(_, access, address, size, value, user):
        site = cpu.reg_read(arm.UC_ARM_REG_PC)
        if address == CHANGED:
            flags.append({"site": hex(site), "width": size, "value": value})
        if address == 0xFFFFFF64:
            flash.append({"site": hex(site), "value": hex(value), "before_dispatcher": not stages})

    for event, hook in ((unicorn.UC_HOOK_CODE, code), (unicorn.UC_HOOK_MEM_READ, read),
                        (unicorn.UC_HOOK_MEM_WRITE, write)):
        cpu.hook_add(event, hook)
    for register, value in ((arm.UC_ARM_REG_CPSR, 0x13), (arm.UC_ARM_REG_SP, 0x203000), (arm.UC_ARM_REG_LR, 0x3F00)):
        cpu.reg_write(register, value)
    cpu.emu_start(0x77B9, 0x3F00, count=30000)
    if len(stages) != len(STAGES) or releases != 1 or bytes(cpu.mem_read(SAVED, CONFIG_SIZE)) != saved:
        raise ValueError("dispatcher sequence or preserved startup source differs")
    before = (2, [0, 150]) if accepted else (0, [0, 140])
    after = (5, [1, 160]) if changed else before
    if [(row["selector"], row["warmup"]) for row in stages] != [before] + [after] * 4:
        raise ValueError("configuration values did not follow the restore, update and reinitialization paths")
    if [row["state"] for row in stages] != [1, 1, 0, 1, 1]:
        raise ValueError("expected the normal state-1, PA28-high and PA28-low reinitialization sequence")
    if [row["flag"] for row in stages] != [0, int(changed), 0, 0, 0] or admissions != [int(changed), 0]:
        raise ValueError("expected an ordinary receive and flag set/clear sequence")
    if flags != ([{"site": site, "width": 1, "value": int(site != "0x7932")}
                  for site in ("0x6270", "0x6298", "0x62b4", "0x6270", "0x7932")] if changed else []):
        raise ValueError("unexpected change-flag stores")
    if flash != [{"site": "0x200d0c", "value": "0x5a00000f", "before_dispatcher": True}]:
        raise ValueError("unexpected flash command along the tested dispatcher path")
    if reloads != [{"site": "0x5f14", "before_dispatcher": True}]:
        raise ValueError("unexpected configuration restore invocation")
    return {"accepted_startup_source": accepted, "ordinary_update_supplied": changed,
            "saved_source_sha256": hashlib.sha256(saved).hexdigest(), "saved_source_preserved": True,
            "stages": stages, "flag_decisions": decisions, "flag_stores": flags,
            "receive_statuses": admissions, "restore_calls": reloads, "flash_command_stores": flash}


def audit(raw):
    if len(raw) != 32000 or hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("use the exact 32,000-byte V2.8.4HF application image")
    return {"format": "quadzilla-config-change-persistence-v1", "raw_sha256": SHA,
            "static": static_evidence(raw),
            "cases": [run_case(raw, accepted, changed) for accepted, changed in itertools.product((False, True), repeat=2)],
            "limits": ["The saved source is supplied off-image memory and is read-only in the harness.",
                       "The PA28 sequence is a supplied pin state; the board route and actual power events are unmeasured.",
                       "The original restore and foreground reinitialization instructions run. No physical flash is modeled.",
                       "The direct reference audit cannot exclude synthesized pointers, uncovered indirect targets or code outside the image."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--json", action="store_true", help="print the result summary as JSON")
    args = parser.parse_args()
    try:
        report = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        parser.exit(1, f"Configuration change replay: {error}. Check the exact image and Unicorn 2.1.4.\n")
    summary = {"cases": len(report["cases"]), "output": str(args.output)}
    print(json.dumps(summary) if args.json else f"Checked {summary['cases']} startup cases. Evidence: {args.output}")


if __name__ == "__main__":
    main()
