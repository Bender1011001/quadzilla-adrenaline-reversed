"""Check exact-image buffer contracts and preserve their open/conditional scope."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / 'audit/tools'))
from audit_buffer_store_context import audit


class BufferStoreContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((ROOT / 'audit/data/buffer_store_context.json').read_text(encoding='utf-8'))
        cls.rows = {r['site']: r for r in cls.doc['stores']}

    def test_address_contracts_do_not_discard_conditions(self):
        for site in ('0x7e30', '0x7e48', '0x7e56', '0x7ede', '0x7ee8'):
            self.assertTrue(self.rows[site]['status'].startswith('conditional-'))
            self.assertIn('14', self.rows[site]['requires'])
        for site in ('0x7fa0', '0x7fc0'):
            self.assertIn('working-list count', self.rows[site]['requires'])
        self.assertEqual(self.rows['0x7fcc']['ordinary_binding'], 'queue_filter count binding')
        self.assertIsNone(self.rows['0x7fcc']['requires'])
        self.assertEqual(self.rows['0x7ec4']['ordinary_binding'], '0x200890')
        self.assertIsNone(self.rows['0x7ec4']['requires'])

    def test_receive_return_buffers_and_open_staging(self):
        for site in ('0x7cee', '0x7d2a', '0x7d5a'):
            self.assertEqual(self.rows[site]['status'], 'caller-stack')
            self.assertTrue(self.rows[site]['receive_trace_witnesses'])
            self.assertIn('0x601c frame SP', self.rows[site]['ordinary_binding'])
        staging = self.rows['0x7d6c']
        self.assertEqual(staging['status'], 'open')
        self.assertIsNone(staging['max_destination_span_bytes'])
        self.assertIsNone(staging['ordinary_binding'])
        self.assertNotIn(staging['site'], self.doc['previous_unresolved_now_classified'])

    def test_copy_fill_caller_ranges_and_exact_static_inventory(self):
        self.assertEqual(self.doc['status_counts'], {'local-stack': 21, 'caller-stack': 6, 'open': 1,
                         'global': 9, 'conditional-local-stack': 2, 'conditional-global': 5})
        self.assertEqual(len(self.rows), 44)
        self.assertEqual(len(self.doc['previous_unresolved_now_classified']), 22)
        for site, expected in {
            '0x853c': {(0x200000, 0x2008A0), (0x200C84, 0x200D28), (0x2006CC, 0x2006F8)},
            '0x8556': {(0x2008A0, 0x200C82)},
        }.items():
            ranges = self.rows[site]['ordinary_binding']
            self.assertEqual({(int(r['start'], 0), int(r['end_exclusive'], 0)) for r in ranges}, expected)
        self.assertNotIn('0x8534', self.rows)

    def test_rejects_unrecognized_firmware(self):
        with self.assertRaisesRegex(ValueError, 'firmware image SHA-256 mismatch'):
            audit(b'')

    def test_replays_report_when_source_is_available(self):
        source = Path(os.environ.get('QUADZILLA_AUDIT_IMAGE', ROOT / 'firmware_v2.8.4HF.bin'))
        if not source.is_file():
            self.skipTest('Supply the original image through QUADZILLA_AUDIT_IMAGE.')
        self.assertEqual(audit(source.read_bytes()), self.doc)


if __name__ == '__main__':
    unittest.main()
