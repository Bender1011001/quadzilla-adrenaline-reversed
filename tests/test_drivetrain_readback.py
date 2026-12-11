"""Check the TC2 expiry to gear, slip and converter-lock readback."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_drivetrain_readback import audit


class DrivetrainReadback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/drivetrain_readback.json").read_bytes())

    def test_response_refresh_and_retained_gear(self):
        initial, before, expired, refreshed, faster = self.report["readbacks"]
        self.assertEqual((before["count"], expired["count"]), (20001, 20002))
        self.assertEqual((before["ready"], expired["ready"], faster["ready"]), (0, 1, 0))
        self.assertEqual(initial["candidates"][2], {"full": 512, "byte": 0})
        self.assertEqual([r["reply_values"]["39"] for r in (initial, before, expired, refreshed, faster)],
                         [0, 0, 0, 1, 0])
        self.assertEqual(faster["reply_values"], {"8": 6, "32": 3, "39": 0, "40": 100})

    def test_circumference_update_precedes_next_speed_conversion(self):
        low, high = self.report["aid_226_updates"]
        self.assertEqual([case["setting"]["circumference_tenths"] for case in (low, high)], [957, 1209])
        self.assertEqual([row["reply_values"]["8"] for row in high["readbacks"]], [58, 58, 74])
        self.assertEqual([row["reply_values"]["39"] for row in high["readbacks"]], [0, 3, 0])
        self.assertEqual([row["reply_values"]["40"] for row in high["readbacks"]], [23, 3, 24])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
