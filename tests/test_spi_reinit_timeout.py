"""Check the original TC2 contribution to SPI reinitialization and reset."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_spi_reinit_timeout import audit


class SpiReinitTimeout(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/spi_reinit_timeout.json").read_bytes())

    def test_only_threshold_crossing_requests_reset(self):
        ready, no_events, before, timeout = self.report["cases"]
        self.assertEqual([r["supplied_tc2_events"] for r in (no_events, before, timeout)], [0, 3001, 3002])
        self.assertEqual([r["mask_after_setup_or_at_wait"] for r in (ready, no_events, before, timeout)],
                         ["0x7064", "0x7024", "0x7024", "0x7024"])
        self.assertIn("0x725c", ready["calls"])
        for case in (no_events, before, timeout):
            self.assertNotIn("0x725c", case["calls"])
        self.assertEqual([r["reset_requests"] for r in (ready, no_events, before)], [[], [], []])
        self.assertEqual(timeout["expiry_stores"][0]["site"], "0x6df4")
        self.assertEqual(timeout["reset_requests"], [{"site": "0x59b0", "address": "0xfffffd00", "value": "0xa500000d"}])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
