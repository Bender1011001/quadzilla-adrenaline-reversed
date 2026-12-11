#!/usr/bin/env python3
"""Audit 19 peripheral, vector scratch and main-state Thumb store destinations."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import struct

from audit_execution_discovery import direct_transfer
from audit_remaining_literals import literal_target
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA


ROOT = Path(__file__).resolve().parents[2]
IMAGE_BASE = 0x4000
SPI_INIT_TX = (0x5790, 0x57B2, 0x57E2, 0x57F8, 0x580E, 0x5824, 0x583A, 0x5850, 0x5866,
               0x587C, 0x5892, 0x58A8, 0x58BE, 0x58D4, 0x58EA, 0x58FE, 0x5914, 0x592A,
               0x5940, 0x5956, 0x596C, 0x5982, 0x5998)
SPI_TX = (*SPI_INIT_TX, 0x5AB4, 0x5AF4, 0x5C8A, 0x5D40, 0x5D72,
          0x5D94, 0x5DC8, 0x5E38, 0x5E7E)
SPI_RX_TX = (0x57CC, 0x5A7C)
AIC_SETUP_CALLS = (0x55E4, 0x77E8, 0x78C0)
OBSERVATIONS = (
    'spi_transfer_emulation', 'spi_initialization_emulation',
    'capture_parser_emulation', 'spi_state_machine_emulation', 'capture_helper_emulation',
    'control_scalar_integration', 'timer_setup_emulation', 'pio_interrupt_emulation',
    'vector_table_alias', 'startup_table_lifetime', 'main_loop_dispatch_emulation',
)


def records(value):
    """Walk nested evidence records, retaining the schemas' optional fields."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from records(item)
    elif isinstance(value, list):
        for item in value:
            yield from records(item)


def audit(raw, root=ROOT):
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('Firmware SHA-256 mismatch. Supply the original V2.8.4HF image.')

    def load(name):
        path = root / 'audit/data' / f'{name}.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['raw_sha256'] != SHA:
            raise ValueError(f'Evidence SHA-256 mismatch in {path}. Regenerate the source evidence.')
        return data

    def word(addr):
        return struct.unpack_from('<I', raw, addr - IMAGE_BASE)[0]

    def halfword(addr):
        return struct.unpack_from('<H', raw, addr - IMAGE_BASE)[0]

    def require(actual, expected, context):
        if actual != expected:
            raise ValueError(f'{context}: expected {expected!r}, got {actual!r}. '
                             'Check the firmware and source evidence.')

    def instructions(site, sequence):
        expected = [int(op, 16) for op in sequence.split()]
        actual = [halfword(site + 2 * i) for i in range(len(expected))]
        require(actual, expected, f'Thumb instruction witness at {site:#x}')

    literal_witnesses = {}

    def literal(site, value, register, isa='thumb'):
        op = halfword(site) if isa == 'thumb' else word(site)
        destination = (op >> 8) & 7 if isa == 'thumb' else (op >> 12) & 15
        addr = literal_target(site, isa, op)
        if addr is None:
            raise ValueError(f'Expected a PC-relative literal load at {site:#x}. Check the source bytes.')
        require(destination, register, f'Literal destination register at {site:#x}')
        require(word(addr), value, f'Literal value at {addr:#x} from {site:#x}')
        literal_witnesses[hex(site)] = {'literal': hex(addr), 'value': hex(value), 'register': f'r{register}'}
        return value

    expected_edges = {
        0x6B64: ('BL', SPI_TX), 0x6B9C: ('BL', SPI_RX_TX),
        0x6FA0: ('BL', (0x538A,)), 0x6FB4: ('BL', (0x757A,)),
        0x73E4: ('BL', (0x77DA,)), 0x6B20: ('BL', (0x7422,)),
        0x7498: ('BL', (0x6B2C,)), 0x74B4: ('BL', (0x6B3A,)),
        0x74E8: ('BL', AIC_SETUP_CALLS), 0x7868: ('B', (0x7990, 0x7A16)),
    }
    raw_edges = load('execution_discovery_audit')['direct_transfers']
    incoming = {}
    for target, (kind, sources) in expected_edges.items():
        edges = [row for row in raw_edges if int(row['target'], 0) == target]
        require(sorted((row['kind'], int(row['site'], 0)) for row in edges),
                [(kind, source) for source in sorted(sources)], f'Audited incoming transfers to {target:#x}')
        for row in edges:
            site = int(row['site'], 0)
            size = 4 if kind == 'BL' else 2
            require(row['isa'], 'thumb', f'Transfer ISA at {site:#x}')
            require(direct_transfer(site, 'thumb', raw[site - IMAGE_BASE:site - IMAGE_BASE + size]),
                    (kind, target, 14), f'Raw unconditional transfer at {site:#x}')
        incoming[hex(target)] = {'kind': kind, 'sites': [hex(site) for site in sorted(sources)]}

    bx = next(row for row in load('indirect_transfer_provenance')['bx_dispositions']
              if row['site'] == '0x4088')
    literal(0x4084, 0x77B9, 0, 'arm')
    require(word(0x4088), 0xE12FFF10, 'Reset BX R0')
    require((bx['target'], bx['target_isa'], bx['source_site']), ('0x77b8', 'thumb', '0x4084'),
            'Audited reset transfer')

    descriptor = literal(0x4116, 0x96C4, 4)
    require(literal(0x4118, 0x96E8, 5), descriptor + 36, 'Descriptor table end')
    instructions(0x4132, '6860 68a1 6822 4281 d1f5')
    length, ram_base, rom_base = struct.unpack_from('<III', raw, descriptor - IMAGE_BASE)
    require((length, ram_base, rom_base), (0x8A0, 0x200000, 0x96E8), 'Initialized-data descriptor')
    pointer_slots = {}
    for slot, source, value in (
        (0x2005E0, 0x9CC8, 0xFFFE0000), (0x2006F8, 0x9DE0, 0xFFFA00C0),
        (0x2006FC, 0x9DE4, 0xFFFA00C4), (0x200798, 0x9E80, 0xFFFFF000),
    ):
        if not ram_base <= slot <= ram_base + length - 4:
            raise ValueError(f'Pointer slot {slot:#x} outside the initialized-data copy.')
        require(rom_base + slot - ram_base, source, f'Initializer for {slot:#x}')
        require(word(source), value, f'Initializer word at {source:#x}')
        pointer_slots[hex(slot)] = {'source': hex(source), 'value': hex(value)}

    # Each site reloads [state + 0x1c], or retains that R0 load on its ordinary path.
    spi_base = word(0x9CC8)
    spi_sources = {}
    for owner, base_site, register, source_map in (
        (0x575C, 0x5786, 6, {site: site - 2 for site in (*SPI_INIT_TX, 0x57CC)}),
        (0x59E8, 0x59EE, 4, {0x5AB4: 0x59FE, 0x5AF4: 0x59FE, 0x5A7C: 0x5A7A, 0x5C8A: 0x5C88}),
        (0x5CF0, 0x5CF6, 5, {0x5D40: 0x5D1A, 0x5D72: 0x5D1A, 0x5D94: 0x5D8A, 0x5DC8: 0x5D8A}),
        (0x5E04, 0x5E30, 7, {0x5E38: 0x5E36, 0x5E7E: 0x5E7C}),
    ):
        require(literal(base_site, 0x2005C4, register) + 0x1C, 0x2005E0, 'SPI pointer slot address')
        for call, load_site in source_map.items():
            require(halfword(load_site), 0x69C0 | (register << 3), f'SPI caller R0 load at {load_site:#x}')
            spi_sources[hex(call)] = {'entry': hex(owner), 'state_base_load': hex(base_site),
                                      'r0_load': hex(load_site)}
    require(set(spi_sources), {hex(site) for site in (*SPI_TX, *SPI_RX_TX)}, 'SPI argument witnesses')

    instructions(0x6B48, '6900 0680 d505 4804 6800 0500 d501 2001 e000 2000 b000 4770')
    literal(0x6B4E, 0xFFFFF43C, 0)
    instructions(0x6B64, 'b570 0006 000c 0015 f7ff ffec 2800 d008 2084 0040 1830')
    instructions(0x6B9C, 'b5f0 0007 000c 0015 001e f7ff ffcf 2800 d00e 4809 6800 2080 0040 1838')
    literal(0x6BAE, 0xFFFE0008, 0)
    tc0_base = literal(0x5388, 0xFFFA0000, 0)
    instructions(0x6FA0, '6a02 03d2 d402')
    literal(0x6FB6, 0x2006F8, 5)
    instructions(0x6FB8, '6828 2100 6001 6868 2115')
    vector_base = 0x80 << 14
    instructions(0x73E4, 'b510 2480 03a4 0a60 2104 6809 4a0f 6812 1812 4291 d015')
    literal(0x73F0, 0x104004, 2)
    instructions(0x73FA, '2100 008a 6813 50a3 1c49 2920 d3f9')
    instructions(0x7408, '2101 008a 2382 035b 589b 181b 50a3 1c49 2906 d3f6')
    for aic_literal, register in ((0x7498, 0), (0x74B4, 0), (0x74EE, 0), (0x77C6, 5)):
        require(literal(aic_literal, 0x200788, register) + 0x10, 0x200798, 'AIC pointer slot address')
    instructions(0x749A, '2188 0049 6902 5851 6141 2192 0049 6900 2200 43d2')
    instructions(0x74B6, '2190 0049 6902 6940')
    instructions(0x74F0, '2292 0052 6903')
    instructions(0x77BC, '2000 2198 0049 2300 43db 4d9e 692a 5053 1c40 280a d3fa')
    aic_base = word(0x9E80)
    main_state = [
        literal(0x7866, 0x200AD2, 0), literal(0x798E, 0x200713, 0), literal(0x7A14, 0x200716, 0),
    ]

    previous = {row['site']: row for row in load('thumb_store_provenance')['stores']}
    stores = {}

    def add(site, entry, sites, formula, condition):
        key = hex(site)
        form = store_form('thumb', halfword(site))
        require(form, previous[key]['form'], f'Raw store form at {site:#x}')
        require(previous[key]['status'], 'unresolved', f'Prior store status at {site:#x}')
        stores[key] = {'site': key, 'entry': hex(entry), 'raw_form': form, 'byte_count': form['width'],
                       'addresses': [hex(addr) for addr in sorted(sites)], 'formula': formula,
                       'condition': condition}

    gate = 'SPI base+0x10 bit 5 and PIO_PDSR bit 11 both set; initialized word[0x2005E0] preserved.'
    for entry, base_offset, sites, offsets in (
        (0x6B64, 0x108, (0x6B7E, 0x6B80, 0x6B82), (0x18, 0, 4)),
        (0x6B9C, 0x100, (0x6BBA, 0x6BBC, 0x6BBE, 0x6BC0, 0x6BC2, 0x6BC8), (0x20, 8, 12, 0, 4, 0x20)),
    ):
        for site, offset in zip(sites, offsets, strict=True):
            total = base_offset + offset
            add(site, entry, [spi_base + total], f'word[0x2005E0] + {total:#x}', gate)
    add(0x6FA6, 0x6FA0, [tc0_base + 0x1C], 'caller literal 0xFFFA0000 + 0x1C',
        'TC0_SR bit 16 clear on the normal call from 0x538A.')
    for site, slot, source in ((0x6FBC, 0x2006F8, 0x9DE0), (0x6FC2, 0x2006FC, 0x9DE4)):
        add(site, 0x6FB4, [word(source)], f'word[{slot:#x}]',
            'Initialized timer block pointer preserved on the normal setup path.')
    mismatch = 'word[0x4] differs from (word[0x104004] + 0x1000) modulo 2**32.'
    for site, start, end in ((0x7400, 0, 32), (0x7414, 1, 6)):
        add(site, 0x73E4, [vector_base + 4 * i for i in range(start, end)],
            f'{vector_base:#x} + 4*i, {start} <= i < {end}', mismatch)
    for site, entry, offset, condition in (
        (0x74AE, 0x7498, 0x124, 'Vector comparison mismatch reaches the flash wrapper and its mask save.'),
        (0x74BE, 0x74B4, 0x120, 'Flash wrapper returns from the copied helper to restore the saved mask.'),
        (0x74F6, 0x74E8, 0x124, 'Normal PIO setup or reinitialization.'),
        (0x77CA, 0x77B8, 0x130, 'Normal reset continuation, ten iterations at one address.'),
    ):
        add(site, entry, [aic_base + offset], f'word[0x200798] + {offset:#x}',
            f'{condition} Initialized AIC pointer preserved.')
    add(0x7868, 0x77B8, main_state, 'R0 literal from 0x7866, 0x798E or 0x7A14',
        'Normal fallthrough from 0x7866, or audited branches at 0x7990 and 0x7A16.')

    observed = defaultdict(dict)
    observations = {name: load(name) for name in OBSERVATIONS}
    for name, document in observations.items():
        for event in records(document):
            site = event.get('pc', event.get('site'))
            if not isinstance(site, str) or site not in stores or not {'address', 'size'} <= event.keys():
                continue
            row = stores[site]
            addr = hex(int(event['address'], 0))
            require(event['size'], row['byte_count'], f'Trace access width at {site} in {name}')
            if addr not in row['addresses']:
                raise ValueError(f'Trace address {addr} at {site} in {name} violates the destination contract.')
            observed[site].setdefault(name, set()).add(addr)

    for site, row in stores.items():
        row['observed_addresses_by_artifact'] = {
            f'audit/data/{name}.json': sorted(addrs, key=lambda addr: int(addr, 0))
            for name, addrs in sorted(observed.get(site, {}).items())
        }
    require(set(observed), set(stores) - {'0x77ca', '0x7868'}, 'Stores with recorded address/width events')

    visit_witnesses = {}
    for name, required in (
        ('startup_table_lifetime', {'0x77ca', '0x7866', '0x7868'}),
        ('main_loop_dispatch_emulation', {'0x7a14', '0x7a16', '0x7868'}),
    ):
        cases = observations[name]['cases']
        count = sum(required <= set(case['visited']) for case in cases)
        if count == 0:
            raise ValueError(f'Missing bounded case visiting {sorted(required)} in {name}. Regenerate the trace.')
        visit_witnesses[f'audit/data/{name}.json'] = {'starts': sorted(required, key=lambda a: int(a, 0)),
                                                     'cases': count}

    return {
        'format': 'quadzilla-peripheral-store-context-v1', 'raw_sha256': SHA,
        'counts': dict(Counter('singleton' if len(s['addresses']) == 1 else 'finite-set' for s in stores.values())),
        'stores': list(stores.values()), 'source_pointer_slots': pointer_slots,
        'incoming_direct_transfers': incoming, 'reset_transfer': {'site': '0x4088', 'target': '0x77b8'},
        'literal_witnesses': literal_witnesses, 'spi_callers': spi_sources,
        'main_state_predecessors': [
            {'site': hex(site), 'literal_load': hex(load), 'address': hex(addr)}
            for site, load, addr in zip((0x7866, 0x7990, 0x7A16), (0x7866, 0x798E, 0x7A14), main_state, strict=True)
        ],
        'instruction_visit_witnesses': visit_witnesses,
        'evidence': {
            'direct_transfers': 'audit/data/execution_discovery_audit.json',
            'reset_transfer': 'audit/data/indirect_transfer_provenance.json',
            'prior_stores': 'audit/data/thumb_store_provenance.json',
        },
        'limits': [
            'Audit applies to immutable V2.8.4HF bytes and the reviewed normal entries, direct transfers and returns.',
            'SPI caller R0 provenance relies on the reviewed ordinary paths from the listed loads to their calls.',
            'SRAM pointer values assume descriptor initialization and intact slots at each load.',
            'Address evidence is checked where an existing trace records the store address and width. Visits to 0x77CA and 0x7868 are instruction-path evidence.',
            'Destination contracts cover only these 19 CPU store sites. Alternate entries, other writers and DMA access remain separate.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path, help='original V2.8.4HF firmware image')
    parser.add_argument('--output', type=Path, required=True, help='path to write the full JSON evidence')
    parser.add_argument('--json', action='store_true', help='print a compact JSON summary')
    args = parser.parse_args()
    try:
        document = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(document, indent=2) + '\n', encoding='utf-8', newline='\n')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')
    summary = {'sites': len(document['stores']), 'counts': document['counts'],
               'sites_with_observations': sum(bool(s['observed_addresses_by_artifact']) for s in document['stores']),
               'output': str(args.output)}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f'{summary["sites"]} normal-entry stores, {summary["sites_with_observations"]} with trace address evidence.')
        print(f'Full per-site evidence: {args.output}')


if __name__ == '__main__':
    main()
