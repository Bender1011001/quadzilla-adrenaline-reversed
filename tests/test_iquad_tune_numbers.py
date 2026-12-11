"""Check the app's decimal quantization and the original firmware responses."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_iquad_tune_numbers import audit, encoded_number


class IquadTuneNumbers(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/iquad_tune_numbers.json").read_bytes())

    def test_scaled_values_and_handler_limits(self):
        fields = self.report["tenth_scaled_fields"]
        self.assertEqual([r["aid"] for r in fields], [17, 59, 61, 137, 138, 139, 140, 141])
        self.assertEqual(sum(r["one_raw_unit_lower"] for r in fields), 1520)
        self.assertEqual([encoded_number(t, 0.1, 0) for t in ("0.0", "0.1", "10.0")], [0, 0, 99])
        knots = [c for c in self.report["cases"] if c["aid"] == 137]
        self.assertEqual([c["working"][-1]["value"] for c in knots], [1267, 1280])
        limit_cases = [c for c in self.report["cases"] if c["aid"] in (85, 15, 111)]
        self.assertEqual([(c["aid"], c["raw"], c["reply"]) for c in limit_cases],
                         [(85, 1000, 1000), (85, 1200, 1200), (15, 15, 14), (111, 0, 1)])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
