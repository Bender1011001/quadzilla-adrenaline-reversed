#!/usr/bin/env python3
"""Check address provenance for the reviewed ARM and relocated Thumb stores."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from audit_execution_discovery import COPY_LENGTH, COPY_RUNTIME, COPY_SOURCE, TEMPLATE_CODE, direct_transfer
from audit_remaining_literals import literal_target
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
IMAGE_BASE = 0x4000

# Exact byte spans for the exception sequencing and copied-helper contracts.
CONTEXTS = {
    'fiq_and_reset': (0x401C, 0x408C, '848560d60a15a8e02b32e55ef65f11b01f36ea5a198f12db45eef6cdc0abe811'),
    'irq': (0x4090, 0x40E0, '296c18d55fe25ff174f114732ba772445efa77d6e0a55a747b17d5ae96df8620'),
    'division_veneers': (0x8574, 0x858C, '66caa2f29129e8c489aa8de4da692d5e65d5076b145ed11c1ca54436077c2b7d'),
    'numeric_status': (0x8958, 0x8968, '17a63fce3d722fbfe159f369761b82156e20d47ce8d2e149c478fb0d8323d87a'),
    'page_write_wrapper': (0x6B20, 0x6B44, 'e76bed5453dbaddcda7309479d4fc8336b93c73c9f137e2f366b67250b857944'),
    'vector_maintenance': (0x73E4, 0x742E, 'c9363cb57996383c4d73011f5327c0e295bb193d931ddec2269c6b013da9de32'),
    'startup_calls': (0x77DA, 0x77E8, 'f9f659c124a3d09ba9191a92c83ca774829ceb5670cf6188cdf2bc4ec1c50dec'),
    'copied_page_write': (0xB124, 0xB17C, '1cb44e24df33fb27d5e504170bd299df5d41156def556949369e8450671370ad'),
    'copied_security_command': (0xB18C, 0xB1B0, '07e5134a1eff26ad2a4f0a5648b5fd016c8a1ffc76de8a44fc5eca9f77ff90cb'),
}

STARTUP = 'startup_relocation_binaryninja.json'
PERSISTENCE = 'startup_persistence_binaryninja.json'
DIVISION = 'integer_runtime_binaryninja.json'
FLOAT = 'soft_float_binaryninja.json'
NUMERIC = 'callback_transitive_stores.json'
OBSERVATIONS = 'vector_table_alias.json'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit(raw, root=ROOT):
    require(hashlib.sha256(raw).hexdigest() == SHA,
            f'firmware SHA-256 mismatch, expected {SHA}')
    loaded = {}

    def load(name):
        if name not in loaded:
            path = root / 'audit/data' / name
            doc = json.loads(path.read_text(encoding='utf-8'))
            require(doc['raw_sha256'] == SHA, f'evidence SHA-256 mismatch in {path}')
            loaded[name] = doc
        return loaded[name]

    def image_bytes(at, length):
        offset = at - IMAGE_BASE
        require(0 <= offset <= len(raw) - length, f'image interval out of bounds at {at:#x}')
        return raw[offset:offset + length]

    def value(at, length=4):
        return int.from_bytes(image_bytes(at, length), 'little')

    instructions = {}

    def decode_span(name, lo, hi, isa, include_stores):
        block = next((r for r in load(name)['ranges']
                      if int(r['start'], 0) <= lo < hi <= int(r['end'], 0)), None)
        expected_arch = 'armv7' if isa == 'arm' else 'thumb2'
        require(block is not None and block['architecture'] == expected_arch,
                f'{name} has no matching {isa} span for {lo:#x}..{hi:#x}')
        cursor = lo
        for ins in block['instructions']:
            at, size = int(ins['address'], 0), ins['length']
            if not lo <= at < hi:
                continue
            require(at == cursor and at not in instructions, f'instruction overlap or gap at {at:#x}')
            if isa == 'arm':
                legal_size = size == 4
            else:
                prefix = value(at, 2) & 0xF800
                transfer = direct_transfer(at, isa, image_bytes(at, size))
                legal_size = (size == 2 and prefix not in {0xE800, 0xF000, 0xF800}) or (
                    size == 4 and transfer is not None and transfer[0] == 'BL')
            require(legal_size and at % (4 if isa == 'arm' else 2) == 0,
                    f'unexpected ARMv4T instruction extent at {at:#x}')
            instructions[at] = (isa, size, ins['text'], name, include_stores)
            cursor += size
        require(cursor == hi, f'incomplete instruction span {lo:#x}..{hi:#x} in {name}')

    for name, lo, hi, isa in (
        (STARTUP, 0x4000, 0x40F8, 'arm'), (DIVISION, 0x8578, 0x8584, 'arm'),
        (DIVISION, 0x8588, 0x8678, 'arm'), (FLOAT, 0x8678, 0x896C, 'arm'),
        (FLOAT, 0x8970, 0x96C4, 'arm'),
    ):
        decode_span(name, lo, hi, isa, True)
    for lo, hi in TEMPLATE_CODE:
        decode_span(STARTUP, lo, hi, 'thumb', True)
    for name, lo, hi in ((DIVISION, 0x8574, 0x8578), (DIVISION, 0x8584, 0x8588),
                         (PERSISTENCE, 0x6B20, 0x6B44), (PERSISTENCE, 0x73E4, 0x742E),
                         (PERSISTENCE, 0x77B8, 0x77F0)):
        decode_span(name, lo, hi, 'thumb', False)

    for label, (lo, hi, digest) in CONTEXTS.items():
        require(lo in instructions and hashlib.sha256(image_bytes(lo, hi-lo)).hexdigest() == digest,
                f'reviewed instruction context differs for {label}')

    descriptor = 0x96DC
    size, runtime, source = struct.unpack('<III', image_bytes(descriptor, 12))
    require((size, runtime, source) == (COPY_LENGTH, COPY_RUNTIME, COPY_SOURCE), 'startup copy descriptor differs')
    require(load('startup_init_emulation.json')['descriptor_copy']['executable_template_bytes'] == size,
            'startup execution artifact disagrees with executable copy length')

    def literal(at):
        isa = instructions[at][0]
        slot = literal_target(at, isa, value(at, 4 if isa == 'arm' else 2))
        require(slot is not None, f'expected a PC-relative word load at {at:#x}')
        return slot, value(slot)

    irq_slot, irq_seed = literal(0x4044)
    require((irq_slot, irq_seed) == (0x40F8, 0x204000), 'startup stack seed differs')
    selector, step, svc_setup = (value(a) for a in (0x406C, 0x4068, 0x4070))
    require((selector, step, svc_setup) == (0xE321F013, 0xE2400060, 0xE1A0D000),
            'supervisor stack initialization sequence differs')
    aic_slot, aic = literal(0x40A4)
    require((aic_slot, aic) == (0x4100, 0xFFFFF000) and literal(0x40C8) == (aic_slot, aic),
            'IRQ AIC base chain differs')
    status_slot, status_address = literal(0x8958)
    require((status_slot, status_address) == (0x896C, 0x200AF8), 'numeric status address differs')

    expected_calls = {0x77DA: 0x73E4, 0x7422: 0x6B20, 0x6B36: 0x200C94, 0x77E4: 0x200CFC}
    discovery = load('execution_discovery_audit.json')['direct_transfers']
    targets = {hex(x) for x in expected_calls.values()} | {'0xb124', '0xb18c'}
    recorded_calls = {int(row['site'], 0): int(row['target'], 0) for row in discovery if row['target'] in targets}
    require(recorded_calls == expected_calls, 'accepted direct caller set differs for startup/template paths')
    for site, target in expected_calls.items():
        require(direct_transfer(site, 'thumb', image_bytes(site, instructions[site][1])) == ('BL', target, 14),
                f'caller instruction differs at {site:#x}')

    def complemented_immediate(at, register):
        mov, mvn = value(at, 2), value(at+2, 2)
        require(mov & 0xFF00 == (0x2000 | (register << 8))
                and mvn == (0x43C0 | (register << 3) | register),
                f'MMIO address producer differs at {at:#x}')
        return (~(mov & 0xFF)) & 0xFFFFFFFF

    require(value(0x73E6, 2) == 0x2480 and value(0x73E8, 2) == 0x03A4,
            'vector staging source producer differs')
    require(value(0x741C, 2) == 0x0022 and value(0x741E, 2) == 0x2180 and value(0x7420, 2) == 0x2000,
            'page-writer caller argument setup differs')
    require(direct_transfer(0x73F8, 'thumb', image_bytes(0x73F8, 2)) == ('B', 0x7426, 0),
            'vector page match no longer skips the caller')
    require(direct_transfer(0xB138, 'thumb', image_bytes(0xB138, 2)) == ('B', 0xB14A, 11)
            and direct_transfer(0xB148, 'thumb', image_bytes(0xB148, 2)) == ('B', 0xB136, 3),
            'page-writer loop branch or condition differs')

    inventory = {row['site']: row for row in load('store_inventory.json')['stores']}
    excluded_rows = load('thumb_store_provenance.json')['excluded_store_sites']
    excluded = {row['site']: row for row in excluded_rows}
    numeric = {row['site']: row for row in load(NUMERIC)['runtime_stores_superset']}
    require(load(NUMERIC)['status_store_predecessor_chain'] == ['0x8958', '0x895c', '0x8960', '0x8964']
            and numeric['0x8964']['address'] == hex(status_address),
            'numeric predecessor chain differs')
    require(not any(row['target'] in {'0x895c', '0x8960', '0x8964'} for row in discovery),
            'accepted direct edge bypasses the numeric status literal')

    fixed = {
        0x40AC: ('irq', aic + 0x100), 0x40CC: ('irq', aic + 0x130),
        0x8964: ('numeric_status', status_address),
        0xB12C: ('copied_page_write', complemented_immediate(0xB126, 3)),
        0xB158: ('copied_page_write', complemented_immediate(0xB14A, 0)),
        0xB194: ('copied_security_command', complemented_immediate(0xB18E, 0)),
        0xB19C: ('copied_security_command', complemented_immediate(0xB196, 0)),
    }
    stacks = {
        0x4028: ('fiq_and_reset', 'supervisor', [1, 2, 3, 12, 14]),
        0x4094: ('irq', 'irq', [14]), 0x409C: ('irq', 'irq', [14]), 0x40A0: ('irq', 'irq', [0]),
        0x40B4: ('irq', 'supervisor', [1, 2, 3, 12, 14]),
        0x8578: ('division_veneers', 'current', [2, 3]), 0x8588: ('division_veneers', 'current', [2, 3]),
        0x893C: (None, 'current', [14]), 0x89B0: (None, 'current', [14]),
        0x8A4C: (None, 'current', [4, 5, 6, 7]), 0x8A50: (None, 'current', [14]),
        0x8AA8: (None, 'current', [4, 5, 6, 7]),
        0x8CFC: (None, 'current', [4, 6]), 0x8EF4: (None, 'current', [4, 6]),
        0xB124: ('copied_page_write', 'current', [4, 5]), 0xB18C: ('copied_security_command', 'current', [14]),
    }
    irq_offsets = {0x4094: -4, 0x409C: -8, 0x40A0: -12}
    rows = []
    for at, (isa, length, text, evidence, include) in sorted(instructions.items()):
        if not include:
            continue
        form = store_form(isa, value(at, 4 if isa == 'arm' else 2)) if length == (4 if isa == 'arm' else 2) else None
        if form is None:
            continue
        site = hex(at)
        require(site in excluded and excluded[site]['isa'] == isa and inventory[site]['form'] == form,
                f'excluded store form or ISA differs at {site}')
        row = dict(site=site, end=hex(at+length), isa=isa, instruction=text, form=form, evidence=[evidence])
        if isa == 'thumb':
            row['runtime_alias'] = hex(runtime + at - source)
        if site in numeric:
            require(numeric[site]['form'] == form, f'numeric store form differs at {site}')
            row['evidence'].append(NUMERIC)
        if at in stacks:
            context, bank, registers = stacks[at]
            require(form['base'] == 13 and form['registers'] == registers and form['writeback']
                    and not form.get('user_bank') and form['offset'] == -4 * len(registers),
                    f'unexpected frame store at {site}')
            row.update(kind='stack-relative', stack_bank=bank, byte_offset=form['offset'],
                       byte_count=4 * len(registers))
            if at in irq_offsets:
                row['irq_entry_sp_offset'] = irq_offsets[at]
        elif at in fixed:
            context, address = fixed[at]
            row.update(kind='fixed', address=hex(address), byte_count=form['width'])
        else:
            require(at == 0xB13C and (form['base'], form['source'], form['width'], form['offset']) == (0, 5, 4, 0),
                    f'no destination contract for excluded store at {site}')
            context = 'copied_page_write'
            row.update(kind='bounded-computed', address_origin='entry R0', count_origin='signed entry R1',
                       byte_count_per_write=4, stride_bytes=4, max_writes=128,
                       write_count='min(128, ceil(max(signed32(entry R1), 0) / 4))', address_bits=32)
        if context is not None:
            row['context'] = context
        rows.append(row)

    require({row['site'] for row in rows} == excluded.keys() and len(rows) == len(excluded_rows),
            'reviewed ARM and copied Thumb instructions do not account for all excluded stores')
    require({row['site'] for row in rows if int(row['site'], 0) in range(0x8678, 0x96C4)} == numeric.keys(),
            'numeric store superset differs')
    trace_cases = {}
    for case in load(OBSERVATIONS)['cases']:
        label = case['mode']
        writes = [(int(w['address'], 0), w['size']) for w in case['vector_writes'] if w['site'] == '0x200cac']
        expected = [] if label == 'match' else [(a, 4) for a in range(0, 128, 4)]
        require(writes == expected and len(writes) == case['synthetic_flash_staging_writes'],
                f'page-writer evidence differs in case {label}')
        trace_cases[label] = len(writes)
        for store in (0xB12C, 0xB158):
            alias = hex(runtime + store - source)
            writes = [(int(w['address'], 0), w['size']) for w in case['vector_writes'] if w['site'] == alias]
            require(writes == ([] if label == 'match' else [(fixed[store][1], 4)]),
                    f'page-writer MMIO observation differs for {alias} in case {label}')
    require(trace_cases == {'match': 0, 'different_sentinel': 32, 'different_image_prefix': 32},
            'unexpected page-writer observation cases')

    return {
        'format': 'quadzilla-arm-template-store-contracts-v1', 'raw_sha256': SHA,
        'counts': dict(Counter(row['kind'] for row in rows)),
        'isa_counts': dict(Counter(row['isa'] for row in rows)),
        'evidence_directory': 'audit/data',
        'contexts': {name: {'start': hex(lo), 'end': hex(hi), 'sha256': digest}
                     for name, (lo, hi, digest) in CONTEXTS.items()},
        'startup_stack_seeds': {
            'irq': hex(irq_seed), 'irq_install_site': '0x4064',
            'supervisor': hex(irq_seed - (step & 0xFF)), 'supervisor_install_site': '0x4070',
            'supervisor_initial_scratch_seed': hex(irq_seed), 'initial_install_site': '0x4044',
            'unmask_site_before_final_supervisor_stack': '0x406c',
        },
        'template_copy': {'descriptor': hex(descriptor), 'source': hex(source),
                          'runtime': hex(runtime), 'byte_count': size},
        'page_writer_normal_caller': {
            'call_sites': ['0x77da', '0x7422', '0x6b36'], 'guard_branch': '0x73f8',
            'condition': 'word at CPU address 0x4 differs from adjusted application word',
            'destination_arg': '0x0', 'byte_count_arg': 128, 'source_arg': '0x200000',
            'write_range': {'start': '0x0', 'end': '0x80', 'word_starts': 32, 'stride_bytes': 4},
            'synthetic_staging_write_counts': trace_cases, 'evidence': OBSERVATIONS,
        },
        'stores': rows,
        'limits': [
            'Normal accepted entries, intact code and literals, valid frames and returns, and valid word accesses are required.',
            'IRQ/FIQ nesting, actual interrupt admission across startup, and current stack placement remain conditional.',
            'Reaching the IRQ end-of-interrupt store requires handler return.',
            'Template stores require execution from the intact startup copy, with its PC-relative literals.',
            'The page-writer range is conditional on the recorded direct caller and guard. The helper itself accepts pointer arguments.',
            'Synthetic page staging is a CPU-address observation. Physical remap and flash effects remain unmeasured.',
            'This store-address account makes no reachability claim for every numeric site or whole-image writer exclusion.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path, help='original V2.8.4HF application image')
    parser.add_argument('--output', required=True, type=Path, help='path for the full JSON evidence')
    parser.add_argument('--json', action='store_true', help='print the short summary as JSON')
    args = parser.parse_args()
    try:
        doc = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8', newline='\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')
    count = len(doc['stores'])
    summary = {'store_sites': count, 'counts': doc['counts'], 'isa_counts': doc['isa_counts'], 'output': str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f'{count} excluded stores checked; full evidence: {args.output}')


if __name__ == '__main__':
    main()
