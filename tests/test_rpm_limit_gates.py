"""Check the separate AID 104 boundaries and the clock qualification of TC0."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_rpm_limit_gates import audit


class RpmLimitGates(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/rpm_limit_gates.json").read_bytes())

    def test_can_term_and_timer_write_part_at_equality(self):
        low, equal, high, busy, changed, *_ = self.report["cases"]
        self.assertEqual([r["captured_rpm"] for r in (low, equal, high)], [3199, 3200, 3201])
        self.assertEqual([r["can_fuel_percentage_term"] for r in (low, equal, high)], [119, 0, 0])
        self.assertEqual([r["pump_write_admitted"] for r in (low, equal, high, busy, changed)],
                         [True, True, False, False, True])
        self.assertEqual([r["calculated_can_fuel_word"] for r in (low, equal, high)], [3981, 1818, 1818])
        self.assertEqual(busy["stored_timer_rc"], equal["stored_timer_rc"])
        self.assertEqual(busy["stores"], [{"site": "0x53b0", "address": "0x200788", "value": 0}])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
