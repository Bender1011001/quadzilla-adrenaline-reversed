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

    def test_hidden_readers_include_the_ordinary_frame_compares(self):
        report = json.loads((ROOT / "audit/data/hidden_setting_readers.json").read_bytes())
        fields = {r["address"]: r for r in report["fields"]}
        for address, mirror, compare in (("0x2006d1", "0x5f54", "0x6314"), ("0x2006d2", "0x5f58", "0x6326"),
                                         ("0x2006d5", "0x5f68", "0x6360"), ("0x2006d6", "0x5f6c", "0x6372")):
            self.assertEqual([r["site"] for r in fields[address]["known_read_sites"]], [mirror])
            self.assertEqual(fields[address]["additional_ordinary_dispatcher_reads"],
                             [{"site": compare, "address": address, "width": 1}])
        self.assertIn("0x73a8", [r["site"] for r in fields["0x200aff"]["known_read_sites"]])
        self.assertIn("0x4a04", [r["site"] for r in fields["0x2006d3"]["known_read_sites"]])
        self.assertIn("0x49b0", [r["site"] for r in fields["0x2006d8"]["known_read_sites"]])
        self.assertEqual(report["thumb_read_counts"], self.report["thumb_read_counts"])

    def test_exact_image_hidden_setting_readers(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        report = json.loads((ROOT / "audit/data/hidden_setting_readers.json").read_bytes())
        self.assertEqual(audit(path.read_bytes(), hidden_settings=True), report)
