"""Check TC2-generated ADC averaging gates and channel-by-channel consumption."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_adc_timer_gates import audit


class AdcTimerGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/adc_timer_gates.json").read_bytes())

    def test_threshold_and_no_fixed_period_afterward(self):
        callback32, callback33, callback34 = self.report["callback_steps"]
        self.assertEqual([c["callback_counter"] for c in (callback32, callback33, callback34)], [32, 33, 34])
        self.assertEqual([c["gates"] for c in (callback32, callback33, callback34)], [[0]*4, [1]*4, [1]*4])
        self.assertEqual([c["active"] for c in (callback32, callback33, callback34)], [1, 1, 1])

    def test_status_bits_consume_only_ready_channels(self):
        before, admitted, already_used, channel4, others = self.report["foreground_cycles"]
        self.assertEqual([len(c["average_writes"]) for c in (before, admitted, already_used, channel4, others)],
                         [0, 4, 0, 1, 3])
        self.assertEqual(channel4["after"]["gates"], [0, 1, 1, 1])
        self.assertEqual(channel4["after"]["pending_channel_mask"], 0xE8)
        self.assertEqual(channel4["adc_start_writes"], [])
        self.assertEqual(others["after"]["gates"], [0]*4)
        self.assertEqual([w["value"] for w in others["adc_start_writes"]], ["0x2"])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
