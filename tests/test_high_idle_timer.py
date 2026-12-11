"""Check delayed high-idle activation through original TC2 and CAN staging."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_high_idle_timer import audit


class HighIdleTimer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/high_idle_timer.json").read_bytes())

    def test_timer_expiry_activates_on_next_cycle_and_stages_fuel_word(self):
        disabled, enabled = self.report["cases"]
        self.assertEqual(disabled["txb2"], [])
        self.assertEqual(enabled["expiry_stores"], [{"index": 10002, "site": "0x6e8a", "value": "0x1"}])
        before, transition, active = enabled["steps"][1:4]
        self.assertEqual((before["timer_count"], before["timer_event"]), (10001, 0))
        self.assertEqual((transition["state"], transition["active"], transition["fresh"]), (3, 0, 1))
        self.assertEqual((active["active"], active["accumulator"], active["fuel_word"]), (1, 410, 2210))
        self.assertEqual([r["d0_d1_word"] for r in enabled["txb2"]], [2210])
        self.assertEqual(enabled["steps"][-1]["fuel_word"], 1800)

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
