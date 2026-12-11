"""Check the original boost and EGT defuel settings through the pump timer."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_backdown_signal_path import audit


class BackdownSignalPath(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/backdown_signal_path.json").read_bytes())

    def test_larger_candidate_and_disable_delay_reach_tc0(self):
        no_defuel, boost, egt, both = self.report["cases"]
        self.assertEqual([tuple(c["steps"][1][k] for k in ("egt_candidate", "boost_candidate"))
                          for c in (no_defuel, boost, egt, both)], [(0, 0), (0, 4), (4, 0), (4, 4)])
        self.assertEqual([r["cycle_counter"] for r in both["steps"]], [249, 250, 251, 500])
        self.assertEqual([r["aid_13_response"] for r in both["steps"]], [0, 4, 4, 0])
        self.assertEqual([r["after_backdown"] for r in both["steps"]], [400, 384, 384, 400])
        self.assertEqual([r["observed_stores"][-1]["value"] for r in both["steps"]], [9603, 9219, 9219, 9603])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
