#!/usr/bin/env python3
"""Account for the selected buffer-helper stores in the exact V2.8.4HF image."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_execution_discovery import direct_transfer
from audit_store_inventory import store_form
from emulate_integer_runtime import SHA

ROOT = Path(__file__).resolve().parents[2]
IMAGE_BASE = 0x4000
STATE = 0x2007C8
FRAME = STATE + 0xC8

# Inclusive entry, exclusive end, source-bound decoder.
BODIES = (
    (0x7CC4, 0x7D7E, 'payload_walker'),
    (0x7D80, 0x7E64, 'frame_reader'),
    (0x7E64, 0x7EB4, 'payload_walker'),
    (0x7EB4, 0x7EFC, 'frame_reader'),
    (0x7F58, 0x7FD6, 'queue_filter'),
    (0x7FD8, 0x800A, 'frame_reader'),
    (0x8530, 0x854A, 'startup_relocation'),
    (0x854C, 0x8562, 'startup_relocation'),
)
# Frame types, call sites, queue list/count offsets from STATE, count producers.
RESPONSE_CALLERS = (
    (2, (0x81D4,), 0x58, 0x24, 'receive queue copy'),
    (5, (0x8200, 0x8240), 0x48, 0x06, 'receive queue copy'),
    (1, (0x8274, 0x82B6), 0x68, 0x0A, 'initialized count; complete producer set open'),
    (3, (0x82EA, 0x832C), 0x78, 0x0D, 'guarded queue setup copy'),
    (0, (0x8388, 0x83F2), 0x88, 0x13, 'initialized source count; wider aliases open'),
    (4, (0x845C, 0x84B4), 0xA8, 0x18, 'initialized source count; wider aliases open'),
)
COPY_CALLERS = (
    ((0x7F1A,), 0x78, 0x0D),
    ((0x80CE,), 0x48, 0x06),
    ((0x80F6,), 0x58, 0x24),
    ((0x837A, 0x83E4), 0x98, 0x14),
    ((0x844E, 0x84A6), 0xB8, 0x19),
)
FILTER_CALLERS = (
    ((0x8126, 0x83C4), 0x98, 0x14),
    ((0x8172, 0x84EC), 0xB8, 0x19),
)
PARSER_CALLERS = (0x80AA, 0x80BA, 0x80E0, 0x8114, 0x8160)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def audit(raw, root=ROOT):
    require(hashlib.sha256(raw).hexdigest() == SHA, 'firmware image SHA-256 mismatch')
    evidence = {}

    def load(name):
        if name not in evidence:
            data = json.loads((root / 'audit/data' / (name + '.json')).read_text())
            require(data['raw_sha256'] == SHA, f'evidence SHA-256 mismatch: {name}')
            evidence[name] = data
        return evidence[name]

    def image(address, count):
        offset = address - IMAGE_BASE
        require(0 <= offset <= len(raw) - count, f'extent outside firmware image: {address:#x}')
        return raw[offset:offset + count]

    def word(address):
        return int.from_bytes(image(address, 4), 'little')

    def instructions(name):
        return {int(i['address'], 0): i for span in load(name + '_binaryninja')['ranges']
                for i in span['instructions']}

    def check_text(decoder, expected):
        decoded = instructions(decoder)
        for address, text in expected.items():
            require(' '.join(decoded[address]['text'].split()) == text,
                    f'{decoder} register-flow anchor changed at {address:#x}')

    def check_calls(target, sites):
        transfers = load('execution_discovery_audit')['direct_transfers']
        selected = {int(r['site'], 0) for r in transfers
                    if r['kind'] == 'BL' and int(r['source_target'], 0) == target}
        require(selected == set(sites), f'accepted direct call sites changed for {target:#x}')
        for site in sites:
            require(direct_transfer(site, 'thumb', image(site, 4)) == ('BL', target, 14),
                    f'raw Thumb BL target mismatch at {site:#x}')

    response_sites = tuple(site for _, sites, *_ in RESPONSE_CALLERS for site in sites)
    copy_sites = tuple(site for sites, *_ in COPY_CALLERS for site in sites)
    filter_sites = tuple(site for sites, *_ in FILTER_CALLERS for site in sites)
    for target, sites in (
        (0x8038, (0x6024,)), (0x7E64, PARSER_CALLERS), (0x7CC4, (0x7EA2,)),
        (0x7D80, (0x7ECA,)), (0x7EB4, response_sites),
        (0x7F58, filter_sites), (0x7FD8, copy_sites),
        (0x8530, (0x4128, 0x5F22)), (0x854C, (0x413E,)),
    ):
        check_calls(target, sites)

    require(all(word(site) == STATE for site in (0x8034, 0x81A4, 0x8500)),
            'reviewed state-base literals changed')
    check_text('selector_update', {0x601C: 'push {r4, r5, r6, r7, lr}', 0x601E: 'sub sp, #0x1c',
                                  0x6020: 'add r1, sp, #8', 0x6022: 'add r0, sp, #0xc'})
    receive_anchors = {0x8038: 'push {r4, r5, r6, r7, lr}', 0x803A: 'sub sp, #8',
                       0x803C: 'movs r4, r0', 0x803E: 'movs r7, r1',
                       0x80C8: 'adds r1, r6, #6', 0x80CC: 'adds r0, #0x48',
                       0x80F0: 'adds r1, #0x24', 0x80F4: 'adds r0, #0x58'}
    for site in PARSER_CALLERS:
        receive_anchors.update({site - 8: 'movs r3, r7', site - 6: 'movs r2, r4',
                                site - 4: 'add r1, sp, #4', site - 2: 'ldr r0, [sp]'})
    for (site, _), lst, cnt in FILTER_CALLERS:
        receive_anchors.update({site - 6: f'adds r1, #{cnt:#x}',
                                site - 2: f'adds r0, #{lst:#x}'})
    check_text('receive_state', receive_anchors)
    check_text('payload_walker', {0x7E68: 'movs r5, r1', 0x7E96: 'push {r0}',
                                 0x7E98: 'ldr r3, [sp, #4]', 0x7CEA: 'ldr r0, [sp, #0x28]'})
    check_text('frame_reader', {0x7DA4: 'cmp r0, #0xe', 0x7DFA: 'cmp r1, #0xf',
                               0x7E2C: 'add r1, sp, #0x10', 0x7E5E: 'pop {r4, r5, r6, r7}',
                               0x7EC8: 'adds r0, r4, #1',
                               0x7FE6: 'movs r3, #0xe'})
    check_text('queue_filter', {0x7F5A: 'sub sp, #0x14', 0x7F6C: 'movs r3, #0xe',
                               0x7F9C: 'add r0, sp, #4', 0x7FBC: 'add r5, sp, #4'})
    check_text('queue_state_owners', {0x7F16: 'adds r1, #0xd', 0x7F18: 'adds r0, #0x78'})
    outgoing_anchors = {0x81C0: 'adds r7, #0xc8', 0x835E: 'adds r1, #0x98',
                        0x8364: 'adds r1, #0x88', 0x8432: 'adds r1, #0xb8',
                        0x8438: 'adds r1, #0xa8'}
    for kind, sites, lst, cnt, _ in RESPONSE_CALLERS:
        for site in sites:
            outgoing_anchors.update({site - 2: 'movs r0, r7', site - 4: f'movs r1, #{kind}'})
            if kind not in (0, 4):
                outgoing_anchors[site - 6] = f'adds r2, #{lst:#x}'
            if kind != 5:
                at = site - (8 if kind in (0, 4) else 10)
                outgoing_anchors[at] = f'adds r3, #{cnt if cnt < 10 else hex(cnt)}'
            else:
                outgoing_anchors[site - 10] = 'adds r3, r6, #6'
    for sites, _, cnt in COPY_CALLERS[3:]:
        for site in sites:
            outgoing_anchors[site - 4] = f'adds r1, #{cnt:#x}'
    for (_, site), _, cnt in FILTER_CALLERS:
        outgoing_anchors[site - 4] = f'adds r1, #{cnt:#x}'
    check_text('outgoing_state', outgoing_anchors)
    queue_filter_evidence = load('queue_filter_callers')['calls']
    require({int(row['call'], 0) for row in queue_filter_evidence} == set(filter_sites),
            'queue filter caller evidence sites changed')
    for row in queue_filter_evidence:
        lo, hi = (int(a, 0) for a in row['window'])
        require(hashlib.sha256(image(lo, hi - lo)).hexdigest() == row['source_bytes_sha256'],
                f'queue filter caller evidence differs at {row["call"]}')

    generic = load('generic_writer_footprints')
    require((word(0x4144), word(0x4148)) == (0x96C4, 0x96E8), 'startup descriptor bounds changed')
    extents = {0x8530: [], 0x854C: []}
    for descriptor in generic['descriptor_operations']:
        site = int(descriptor['descriptor'], 0)
        count, dest, source = (word(site + delta) for delta in (0, 4, 8))
        target = 0x854C if source == dest else 0x8530
        require((hex(target), hex(dest), hex(source), count, hex(dest + count)) ==
                (descriptor['helper'], descriptor['destination'], descriptor['source'],
                 descriptor['byte_count'], descriptor['end_exclusive']),
                f'startup descriptor evidence differs at {site:#x}')
        extents[target].append({'call': hex(0x413E if source == dest else 0x4128),
                                'start': hex(dest), 'end_exclusive': hex(dest + count),
                                'bytes': count, 'startup_descriptor': hex(site)})
    config = load('config_restore_emulation')
    accepted = next(row for row in config['cases'] if row['copied'])
    count, dest = config['length'], int(config['destination'], 0)
    require(count == generic['config_copy']['byte_count'] and hex(dest) == generic['config_copy']['destination'],
            'configuration copy extent differs across evidence')
    require(len(accepted['config_writes']) == count and
            {int(row['address'], 0) for row in accepted['config_writes']} == set(range(dest, dest + count)),
            'accepted configuration copy trace differs from its destination span')
    check_text('config_restore', {0x8534: 'cmp r2, #0'})
    config_binding = {'call': '0x5f22', 'start': hex(dest), 'end_exclusive': hex(dest + count),
                      'bytes': count, 'requires': 'accepted stored configuration'}
    extents[0x8530].append(config_binding)

    def bindings(groups):
        return [{'calls': [hex(site) for site in sites], 'list': hex(STATE + lst),
                 'count': hex(STATE + cnt)} for sites, lst, cnt in groups]

    response = bindings([(sites, lst, cnt) for _, sites, lst, cnt, _ in RESPONSE_CALLERS])
    for row, (kind, _, _, cnt, producer) in zip(response, RESPONSE_CALLERS):
        init = image(0x96E8 + STATE + cnt - 0x200000, 1)[0]
        require(init == 0, f'response count startup value changed at {row["count"]}')
        row.update(frame_type=kind, frame=hex(FRAME), initial_count=init, count_producer=producer)

    callers = {'response': response, 'queue_copy': bindings(COPY_CALLERS),
               'queue_filter': bindings(FILTER_CALLERS)}
    selected_traces = {'type1', 'type2_armed', 'type3', 'type4'}
    traced = {site: [] for site in (0x7CEE, 0x7D2A, 0x7D5A, 0x7D6C)}
    for case in load('receive_state_emulation')['cases']:
        if case['label'] not in selected_traces:
            continue
        for write in case['writes']:
            site = int(write['pc'], 0)
            if site not in traced:
                continue
            address = int(write['address'], 0)
            require(write['size'] == 1 and
                    (site == 0x7D6C or address == (0x201100 if site == 0x7CEE else 0x201000)),
                    f'expected normal receive destination changed at {site:#x}')
            traced[site].append({'case': case['label'], 'address': hex(address)})
    require(all(traced.values()), 'normal receive trace coverage incomplete')

    admitted = 'incoming list count <= 14 on response types that defer AIDs'
    working = 'current working-list count <= 14 from reviewed producers'
    intact_reader = 'reader preserves saved frame pointer: type 2/4, or ' + admitted
    parent = '0x601c -> 0x8038 -> 0x7e64 ordinary frames'
    specs = {
        0x7CEE: ('caller-stack', 'incoming count pointer (fifth argument)', 1, '0x601c frame SP+8', parent),
        0x7D2A: ('caller-stack', 'entry R3 + emitted index, type 2/4', 14, '0x601c frame SP+0xc + index', parent),
        0x7D5A: ('caller-stack', 'entry R3 + emitted index, resolved AID', 14, '0x601c frame SP+0xc + index', parent),
        0x7D6C: ('open', 'current staging cursor derived from table-1 resolver and value state', None, None,
                 'trace witnesses only; destination extent and pointer lifetime remain open'),
        0x7D90: ('global', 'entry R0 + payload index, type 2/4', 14, '0x200891..0x20089e', None),
        0x7E00: ('global', 'entry R0 + payload index, resolved AID', 14, '0x200891..0x20089e', None),
        0x7E14: ('global', 'entry R0 + payload index, value bytes', 14, '0x200891..0x20089e', None),
        0x7E30: ('conditional-local-stack', 'entry SP-0x30 + deferred index', 14, None, admitted),
        0x7E48: ('conditional-global', 'entry R2 + deferred index', 14, 'response list binding', admitted),
        0x7E56: ('conditional-global', 'entry R3', 1, 'response count binding',
                 'type 2/4 has no deferred stores; otherwise ' + admitted),
        0x7E6C: ('caller-stack', 'entry R1', 1, '0x8038 frame SP+4', parent),
        0x7E72: ('caller-stack', 'entry R3', 1, '0x601c frame SP+8', parent),
        0x7E92: ('caller-stack', 'entry R1', 1, '0x8038 frame SP+4', parent),
        0x7EC4: ('global', 'entry R0, initial header', 1, '0x200890', None),
        0x7EDE: ('conditional-global', 'entry R0, final header', 1, '0x200890', intact_reader),
        0x7EE8: ('conditional-global', 'entry R0 + payload length + 1', 15, '0x200891..0x20089f', intact_reader),
        0x7FA0: ('conditional-local-stack', 'entry SP-0x28 + retained index', 14, None, working),
        0x7FC0: ('conditional-global', 'entry R0 + retained index', 14, 'queue_filter list binding', working),
        0x7FCC: ('global', 'entry R1', 1, 'queue_filter count binding', None),
        0x7FF2: ('global', 'entry R0 + index, with count min(entry R3, 14)', 14, 'queue_copy list binding', None),
        0x8002: ('global', 'entry R1, on nonzero destination and request', 1, 'queue_copy count binding', None),
        0x853C: ('global', 'entry R0 + index, with length entry R2', 2208, extents[0x8530], None),
        0x8556: ('global', 'entry R0 + index, with length entry R2', 994, extents[0x854C], None),
    }

    inventory = {int(r['site'], 0): r for r in load('store_inventory')['stores']}
    previous = {int(r['site'], 0): r for r in load('thumb_store_provenance')['stores']}
    stores = []
    for entry, end, decoder in BODIES:
        decoded = instructions(decoder)
        cursor = entry
        body_sites = set()
        while cursor < end:
            row = decoded[cursor]
            form = store_form('thumb', int.from_bytes(image(cursor, 2), 'little'))
            if form is not None:
                saved = previous[cursor]
                require(form == inventory[cursor]['form'] == saved['form'],
                        f'raw store form differs from evidence at {cursor:#x}')
                store = {'entry': hex(entry), 'site': hex(cursor), 'form': form,
                         'instruction': row['text'], 'previous_status': saved['status']}
                if cursor in specs:
                    status, symbolic, span, binding, assumption = specs[cursor]
                    require(saved['status'] == 'unresolved', f'previous classification changed at {cursor:#x}')
                    store.update(status=status, symbolic_destination=symbolic,
                                 max_destination_span_bytes=span, ordinary_binding=binding, requires=assumption)
                else:
                    require(saved['status'] == 'stack-relative',
                            f'missing contextual store contract for {cursor:#x}')
                    store.update(status='local-stack', entry_sp_offset=saved['entry_sp_offset'],
                                 max_destination_span_bytes=saved['byte_count'])
                if cursor in traced:
                    store['receive_trace_witnesses'] = traced[cursor]
                body_sites.add(cursor)
                stores.append(store)
            cursor += row['length']
        require(cursor == end and body_sites == {site for site in inventory if entry <= site < end},
                f'accepted store coverage differs at {entry:#x}')

    return {'format': 'quadzilla-buffer-store-context-v1', 'raw_sha256': SHA,
            'entries': [hex(entry) for entry, _, _ in BODIES], 'callers': callers,
            'evidence': sorted(name + '.json' for name in evidence),
            'status_counts': dict(Counter(row['status'] for row in stores)),
            'previous_unresolved_now_classified': [row['site'] for row in stores
                                                  if row['previous_status'] == 'unresolved'
                                                  and row['status'] != 'open'],
            'stores': stores,
            'limits': [
                'Destination spans count possible addressed bytes, not the number written at every invocation.',
                'Bindings apply to the verified direct normal-call contexts. A symbolic destination is not a pointer-validity or buffer-allocation proof.',
                'Response payload and queue copy caps come from their helper code. Deferred-list and working-list bounds depend on admitted counts and ordinarily preserved stacks.',
                'The selected receive traces use test caller buffers. Their observed addresses do not replace the frame-relative bindings for the original 0x601c caller.',
                'The 0x7d6c staging write has normal observations only. Complete pointer lifetime, all admitted value lengths, and global footprint remain open.',
                'No exclusion of indirect entries, other aliases, asynchronous writers, DMA, or effects outside the listed bodies.',
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--output', type=Path, required=True, help='write the complete JSON evidence')
    parser.add_argument('--json', action='store_true', help='print a compact JSON summary')
    args = parser.parse_args()
    try:
        doc = audit(args.image.read_bytes())
        args.output.write_text(json.dumps(doc, indent=2) + '\n', encoding='utf-8')
    except (KeyError, ValueError, OSError) as exc:
        parser.exit(1, f'buffer store audit failed: {exc}\n')
    summary = {'output': str(args.output), 'stores': len(doc['stores']),
               'status_counts': doc['status_counts'],
               'previous_unresolved_now_classified': len(doc['previous_unresolved_now_classified'])}
    if args.json:
        print(json.dumps(summary))
    else:
        print(f"{summary['stores']} store sites, {summary['previous_unresolved_now_classified']} "
              f"previously unresolved sites classified. Full evidence: {args.output}")


if __name__ == '__main__':
    main()
