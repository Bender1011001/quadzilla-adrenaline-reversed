"""Check the downstream effects and independent responses of unlisted settings."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_hidden_setting_readbacks import audit


class HiddenSettingReadbacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/hidden_setting_readbacks.json").read_bytes())

    def test_own_response_and_downstream_changes_are_distinct(self):
        cases = {row["aid"]: row for row in self.report["cases"]}
        self.assertEqual(set(cases), {10, 64, 80, 82, 151})
        for case in cases.values():
            self.assertNotEqual(case["before_working"], case["after_working"])
            self.assertEqual(case["before_reply"], case["after_reply"])
        egt = cases[10]["downstream"]
        self.assertEqual(egt["average_before"], egt["average_in_update_cycle"])
        self.assertEqual(egt["readback_after_32_new_samples"] - egt["average_before"], 20)
        self.assertEqual(cases[64]["downstream"], {"aid": 181, "ratio_before": 3, "ratio_after": 0})

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
