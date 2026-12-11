"""The excluded-store evidence stays cross-linked without a private image."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests._paths import ROOT


DATA = ROOT / 'audit/data'
TOOL = ROOT / 'audit/tools/audit_arm_template_stores.py'


def load(name):
    return json.loads((DATA / name).read_text(encoding='utf-8'))


class ArmTemplateStoreContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load('arm_template_store_contracts.json')
        cls.stores = {r['site']: r for r in cls.doc['stores']}

    def test_excluded_partition_and_boundaries(self):
        provenance = load('thumb_store_provenance.json')
        inventory = load('store_inventory.json')
        excluded = {r['site']: r for r in provenance['excluded_store_sites']}
        inventoried = {r['site']: r for r in inventory['stores']}
        self.assertEqual(self.doc['raw_sha256'], provenance['raw_sha256'])
        self.assertEqual(self.doc['raw_sha256'], inventory['raw_sha256'])
        self.assertEqual(len(self.doc['stores']), 24)
        self.assertEqual(self.stores.keys(), excluded.keys())
        self.assertEqual(self.doc['isa_counts'], {'arm': 17, 'thumb': 7})
        self.assertEqual(self.doc['counts'], {'stack-relative': 16, 'fixed': 7, 'bounded-computed': 1})
        for site, row in self.stores.items():
            with self.subTest(site=site):
                self.assertEqual(row['isa'], excluded[site]['isa'])
                self.assertEqual(row['form'], inventoried[site]['form'])
                size = 4 if row['isa'] == 'arm' else 2
                self.assertEqual(int(row['end'], 0) - int(site, 0), size)

    def test_exception_stack_banks_and_mmio(self):
        self.assertEqual([self.stores[site]['stack_bank'] for site in ('0x4028', '0x40b4')],
                         ['supervisor', 'supervisor'])
        self.assertEqual([self.stores[site]['irq_entry_sp_offset'] for site in ('0x4094', '0x409c', '0x40a0')],
                         [-4, -8, -12])
        seeds = self.doc['startup_stack_seeds']
        self.assertLess(int(seeds['unmask_site_before_final_supervisor_stack'], 0),
                        int(seeds['supervisor_install_site'], 0))
        self.assertEqual(seeds['supervisor'], '0x203fa0')
        self.assertEqual((self.stores['0x40ac']['address'], self.stores['0x40cc']['address']),
                         ('0xfffff100', '0xfffff130'))
        self.assertEqual((self.stores['0x8964']['address'], self.stores['0x8964']['byte_count']), ('0x200af8', 1))

    def test_template_aliases_and_normal_caller_range(self):
        copy = self.doc['template_copy']
        src, dst = int(copy['source'], 0), int(copy['runtime'], 0)
        for row in self.stores.values():
            if row['isa'] == 'thumb':
                with self.subTest(site=row['site']):
                    self.assertEqual(int(row['runtime_alias'], 0), int(row['site'], 0) - src + dst)
        staging = self.stores['0xb13c']
        self.assertEqual(staging['kind'], 'bounded-computed')
        self.assertEqual(staging['max_writes'], 128)
        caller = self.doc['page_writer_normal_caller']
        self.assertEqual(caller['call_sites'], ['0x77da', '0x7422', '0x6b36'])
        footprint = caller['write_range']
        expected = list(range(int(footprint['start'], 0), int(footprint['end'], 0), footprint['stride_bytes']))
        self.assertEqual(len(expected), footprint['word_starts'])
        for case in load('vector_table_alias.json')['cases']:
            with self.subTest(case=case['mode']):
                addresses = [int(w['address'], 0) for w in case['vector_writes'] if w['site'] == staging['runtime_alias']]
                self.assertEqual(addresses, [] if case['mode'] == 'match' else expected)
                self.assertEqual(caller['synthetic_staging_write_counts'][case['mode']], len(addresses))

    def test_cli_rejects_another_image_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            image, output = path / 'image.bin', path / 'output.json'
            image.write_bytes(b'not the pinned firmware')
            result = subprocess.run([sys.executable, str(TOOL), str(image), '--output', str(output), '--json'],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertIn('firmware SHA-256 mismatch', result.stderr)
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
