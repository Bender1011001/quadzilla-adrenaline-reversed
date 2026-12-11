"""Verify normal-entry store footprints and predecessor-specific bounds."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / 'audit/tools'))
from audit_peripheral_store_context import audit


class PeripheralStoreContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = json.loads((ROOT / 'audit/data/peripheral_store_context.json').read_text(encoding='utf-8'))
        cls.rows = {int(row['site'], 0): row for row in cls.document['stores']}

    def test_all_mmio_sites_have_exact_address_and_width(self):
        expected = {
            0x6B7E: 0xFFFE0120, 0x6B80: 0xFFFE0108, 0x6B82: 0xFFFE010C,
            0x6BBA: 0xFFFE0120, 0x6BBC: 0xFFFE0108, 0x6BBE: 0xFFFE010C,
            0x6BC0: 0xFFFE0100, 0x6BC2: 0xFFFE0104, 0x6BC8: 0xFFFE0120,
            0x6FA6: 0xFFFA001C, 0x6FBC: 0xFFFA00C0, 0x6FC2: 0xFFFA00C4,
            0x74AE: 0xFFFFF124, 0x74BE: 0xFFFFF120, 0x74F6: 0xFFFFF124, 0x77CA: 0xFFFFF130,
        }
        self.assertEqual(set(self.rows), set(expected) | {0x7400, 0x7414, 0x7868})
        for site, addr in expected.items():
            with self.subTest(site=hex(site)):
                self.assertEqual(self.rows[site]['addresses'], [hex(addr)])
                self.assertEqual(self.rows[site]['byte_count'], 4)
        self.assertEqual(len(self.document['incoming_direct_transfers']['0x6b64']['sites']), 32)
        self.assertEqual(len(self.document['spi_callers']), 34)

    def test_vector_words_and_finite_main_state_predecessors(self):
        self.assertEqual(self.rows[0x7400]['addresses'], [hex(a) for a in range(0x200000, 0x200080, 4)])
        self.assertEqual(self.rows[0x7414]['addresses'], [hex(a) for a in range(0x200004, 0x200018, 4)])
        self.assertEqual(self.rows[0x7868]['addresses'], ['0x200713', '0x200716', '0x200ad2'])
        self.assertEqual(self.rows[0x7868]['byte_count'], 1)
        self.assertEqual(self.document['main_state_predecessors'], [
            {'site': '0x7866', 'literal_load': '0x7866', 'address': '0x200ad2'},
            {'site': '0x7990', 'literal_load': '0x798e', 'address': '0x200713'},
            {'site': '0x7a16', 'literal_load': '0x7a14', 'address': '0x200716'},
        ])
        self.assertEqual([site for site, row in self.rows.items() if not row['observed_addresses_by_artifact']],
                         [0x77CA, 0x7868])

    def test_raw_image_regenerates_when_available(self):
        image = Path(os.environ.get('QUADZILLA_AUDIT_IMAGE', ROOT / 'firmware_v2.8.4HF.bin'))
        if not image.is_file():
            self.skipTest('Supply the original image through QUADZILLA_AUDIT_IMAGE.')
        self.assertEqual(audit(image.read_bytes()), self.document)

    def test_wrong_image_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Firmware SHA-256 mismatch'):
            audit(bytes(32000))


if __name__ == '__main__':
    unittest.main()
