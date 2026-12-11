"""Check that the normal timing writers stay within unsigned 16-bit staging."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_can_timing_writers import audit, caller_store


class CanTimingWriters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/can_timing_writer_bounds.json").read_bytes())

    def test_timing_producer_ranges_and_writer_sites(self):
        scope = self.report["scope"]
        addresses = {row["address"]: [writer["site"] for writer in row["writer_sites"]] for row in scope["words"]}
        self.assertEqual(addresses["0x200604"], ["0x4cc2", "0x5278", "0x853c"])
        self.assertEqual(addresses["0x2005e8"], ["0x5ad4", "0x853c"])
        self.assertFalse(scope["ordinary_staging_overlap"])
        self.assertEqual(scope["calculated_timing_range"], [1024, 3840])
        self.assertEqual(scope["copy_timing_range"], [0, 65535])
        self.assertEqual(caller_store(0xFFFFFFFF, 3840), 3840)

    def test_unsigned_copy_and_staging_include_both_endpoints(self):
        for case, raw, staged in zip(self.report["cases"], (0, 256, 32768, 65535),
                                     ("0000", "0001", "0080", "ffff"), strict=True):
            self.assertEqual((case["captured_d4_d5"], case["staged_d4_d5_le"]), (raw, staged))
            self.assertEqual([row["site"] for row in case["timing_stores"]], ["0x5278", "0x4cc2"])
            self.assertEqual(int(case["timing_stores"][-1]["value"], 0), raw)
            self.assertEqual(case["tx_state_out"], 5)

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
