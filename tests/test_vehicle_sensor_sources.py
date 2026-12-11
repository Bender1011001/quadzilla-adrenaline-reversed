"""Keep the analog readbacks and shared ADC selector tied to firmware evidence."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_vehicle_sensor_sources import audit


class VehicleSensorSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/vehicle_sensor_sources.json").read_bytes())

    def test_shared_selector_controls_two_gauges(self):
        cases = self.report["cases"]
        self.assertEqual(len(cases), 8)
        for case in cases:
            page = int(case["adc3_sample"] >= 676)
            self.assertEqual(case["selected_page"], page)
            self.assertEqual(case["readback"]["1"], 63 if page else 66)
            self.assertEqual(case["readback"]["6"], 2 if page else 80)
        self.assertEqual({(row["previous_page"], row["selected_page"]) for row in cases},
                         {(0, 0), (0, 1), (1, 0), (1, 1)})

    def test_egt_offset_reaches_backdown_and_readback(self):
        for case in self.report["cases"]:
            expected = 1055 + case["adc4_offset"]
            self.assertEqual(case["backdown_first_input"], expected)
            self.assertEqual(case["readback"]["75"], expected)
            self.assertEqual(case["readback"]["0"], 81)
            self.assertEqual(case["readback"]["76"], 143)
            self.assertEqual([r["site"] for r in case["response_stores"]],
                             ["0x543e", "0x5442", "0x5448", "0x552e", "0x5536", "0x553a", "0x557e"])

    def test_replay_with_original_image(self):
        image = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not image.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(image.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
