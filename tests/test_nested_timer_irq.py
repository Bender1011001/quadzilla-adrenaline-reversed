"""Check nested original timer callbacks and the PIO rearm boundary."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_nested_timer_irq import audit


class NestedTimerIrq(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/nested_timer_irq.json").read_bytes())

    def test_counter_phase_and_exception_order(self):
        earlier, later = self.report["cases"]
        self.assertEqual([c["first_following_tc2_irq_to_reenable_pio"] for c in (earlier, later)], [6, 7])
        self.assertEqual([c["after_outer_return"]["reset"] for c in (earlier, later)], [0, 1])
        self.assertEqual([c["after_outer_return"]["rearm_count"] for c in (earlier, later)], [1, 0])
        for case in (earlier, later):
            self.assertEqual(case["nested_irq_order"], [14, 12])
            self.assertEqual(case["nested_acknowledgement_order"], [12, 14])
            self.assertEqual(case["stack_depth_below_foreground"], {"irq": 24, "supervisor": 60})
            self.assertFalse(case["after_outer_return"]["pio_enabled"])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)
