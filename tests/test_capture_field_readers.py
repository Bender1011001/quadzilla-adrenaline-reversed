"""Check the reader audit's neighboring positive controls and source identity."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_capture_field_readers import audit


class CaptureFieldReaders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/capture_field_readers.json").read_bytes())

    def test_adjacent_readers_and_unresolved_counts_are_retained(self):
        fields = {r["address"]: r for r in self.report["fields"]}
        self.assertEqual([r["site"] for r in fields["0x2005d9"]["known_read_sites"]], ["0x55a2"])
        self.assertEqual([r["site"] for r in fields["0x2005db"]["known_read_sites"]], ["0x517a"])
        self.assertEqual(fields["0x2005da"]["known_read_sites"], [])
        self.assertEqual(fields["0x2005dc"]["known_read_sites"], [])
        self.assertEqual(fields["0x2005da"]["scoped_store_sites"], ["0x5b26", "0x853c"])
        self.assertEqual(fields["0x2005dc"]["scoped_store_sites"], ["0x5c0e", "0x853c"])
        self.assertEqual(self.report["thumb_read_counts"]["unresolved"], len(self.report["unresolved_thumb_reads"]))

    def test_exact_image(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        self.assertEqual(audit(path.read_bytes()), self.report)
