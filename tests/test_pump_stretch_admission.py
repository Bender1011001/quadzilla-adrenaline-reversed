"""Check ordinary AID admission, the saved enable and the TC0 boundary."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_pump_stretch_admission import audit


class PumpStretchAdmission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/pump_stretch_admission.json").read_bytes())

    def test_saved_flag_and_3200_rpm_enable_the_lower_clamp(self):
        cases = self.report["cases"]
        self.assertEqual(len(cases), 8)
        self.assertEqual(self.report["writer_evidence"]["stretch_table"]["range"], [0, 100])
        self.assertEqual(self.report["writer_evidence"]["clamp_enable_default"], 0)
        for case in cases:
            with self.subTest(source=case["config_source_enable"], rpm=case["rpm"], pedal=case["pedal_data_byte"]):
                first = case["first_timer_request"]
                enabled = case["config_source_enable"] == 1 and case["rpm"] == 3200
                unadjusted = 13 if case["working_settings"][0] == 800 else 308
                target = 410 if enabled else unadjusted
                self.assertEqual(first["optional_clamp_entered"], enabled)
                self.assertEqual(case["maximum_pre_clamp_stretch"], unadjusted)
                self.assertEqual(first["final_stretch"], target)
                self.assertEqual([w["value"] for w in case["write_events"]], [24 * target + 3] * 6)

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
