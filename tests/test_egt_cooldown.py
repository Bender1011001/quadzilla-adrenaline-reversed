"""Check the EGT average and timer ordering behind the cooldown decision."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_egt_cooldown import audit


class EgtCooldown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/egt_cooldown.json").read_bytes())
        cls.offset_report = json.loads((ROOT / "audit/data/egt_offset_cooldown.json").read_bytes())

    def test_expiry_order_and_pa24_commands(self):
        late, early = [case["steps"] for case in self.report["cases"]]
        for steps in (late, early):
            self.assertEqual(steps[2]["before"]["egt_average"], 362)
            self.assertEqual(steps[2]["after"]["egt_average"], 351)
            self.assertEqual(steps[3]["after"]["short_active"], 1)
            self.assertEqual(steps[4]["after"]["short_expired"], 0)
            self.assertEqual(steps[-2]["after"]["short_count"], 4002)
            self.assertEqual(steps[-2]["after"]["short_expired"], 1)
        self.assertEqual(late[-1]["ready_ad4_code"], early[-3]["ready_ad4_code"])
        self.assertEqual(late[-1]["adc_passes"], 0)
        self.assertEqual(late[-1]["after"]["main_state"], 3)
        self.assertEqual([w["command"] for w in late[-1]["pa24_commands"]], ["set", "clear"])
        self.assertEqual(early[-1]["after"]["main_state"], 2)
        self.assertEqual(early[-1]["after"]["short_expired"], 0)
        self.assertEqual([w["command"] for w in early[-1]["pa24_commands"]], ["set"])

    def test_hidden_offset_changes_the_output_at_the_same_adc_code(self):
        base, changed = self.offset_report["cases"]
        self.assertEqual((base["aid_10_offset"], changed["aid_10_offset"]), (0, 20))
        self.assertEqual((base["cold_sample"], changed["cold_sample"]), (32, 52))
        for case, average, active, commands in ((base, 351, 1, ["set", "clear"]), (changed, 352, 0, ["set"])):
            cold, decision, timer, end = case["steps"][-4:]
            self.assertEqual((cold["before"]["egt_average"], cold["ready_ad4_code"]), (362, 0))
            self.assertEqual((decision["before"]["egt_average"], decision["after"]["short_active"]), (average, active))
            self.assertEqual((timer["callbacks"], timer["after"]["short_expired"]), (4002, active))
            self.assertEqual([w["command"] for w in end["pa24_commands"]], commands)

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        raw = path.read_bytes()
        self.assertEqual(audit(raw), self.report)
        self.assertEqual(audit(raw, offset_setting=True), self.offset_report)
