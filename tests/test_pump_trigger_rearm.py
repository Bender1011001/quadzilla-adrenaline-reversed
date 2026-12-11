"""Check the GPIO, TC0 and TC2 rearm sequence and its comparison."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_pump_trigger_rearm import audit


class PumpTriggerRearm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/pump_trigger_rearm.json").read_bytes())

    def test_rearm_depends_on_tc0_completion_in_the_sampled_sequence(self):
        comparison, completed = self.report["cases"]
        self.assertEqual(comparison["rearm_callback_numbers"], [])
        self.assertEqual(completed["rearm_callback_numbers"], [7])
        by_count = {c["tc2_index"]: c for c in completed["sampled_callbacks"] if c["source"] == 14}
        self.assertFalse(by_count[6]["trigger_enabled"])
        self.assertTrue(by_count[7]["trigger_enabled"])
        self.assertEqual(by_count[7]["flags"]["ready"], 1)
        self.assertEqual(by_count[7]["age_count"], 1)
        self.assertEqual(completed["first_age_elapsed_callback_after_tc0"], 1008)
        self.assertEqual(by_count[1008]["flags"]["age_elapsed"], 1)

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
