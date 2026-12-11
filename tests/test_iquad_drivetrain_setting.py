"""Test the ordinary six-byte setting and resulting original drivetrain response."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_iquad_drivetrain_setting import audit, formatter_tenths


class IquadDrivetrainSetting(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/iquad_drivetrain_setting.json").read_bytes())

    def test_formatter_and_ordinary_ack(self):
        domain = self.report["formatter_domain"]
        reduced = domain["one_tenth_lower_inputs"]
        self.assertEqual((domain["count"], len(reduced), domain["unchanged_count"]), (253, 101, 152))
        self.assertEqual([formatter_tenths(x) for x in ("95.7", "95.8", "100.1", "120.9")], [956, 958, 1000, 1209])
        app, comparison, no_selection, selected = self.report["cases"]
        self.assertEqual(app["working_selectors"], no_selection["working_selectors"])
        self.assertEqual(selected["working_selectors"], [2, 1])
        self.assertTrue(all(c["ack_descriptor"]["frame"] == "22e2db" for c in self.report["cases"]))
        self.assertEqual(app["readbacks"][-1]["reply_values"], {"8": 4, "32": 242, "39": 0, "40": 100})
        self.assertEqual(comparison["readbacks"][-1]["reply_values"], {"8": 5, "32": 3, "39": 0, "40": 0})

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
