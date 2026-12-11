"""Check startup readiness using the original TC2 interrupt path."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_tc2_startup_wait import audit


class Tc2StartupWait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads((ROOT / "audit/data/tc2_startup_wait.json").read_bytes())
        cls.cases = {c["irq_entries"]: c for c in report["cases"]}
        cls.report = report

    def test_only_the_502nd_callback_sets_the_event(self):
        for count, case in self.cases.items():
            ready = count >= 502
            self.assertEqual(case["dispatcher_reached"], ready)
            self.assertEqual(case["last_wait_state"]["count"], min(count, 502))
            self.assertEqual(case["last_wait_state"]["event"], int(ready))
            self.assertEqual(case["stop_pc"], "0x78e4" if ready else "0x7836")
            self.assertEqual([w["irq"] for w in case["event_stores"]], [502] if ready else [])
            self.assertEqual(case["source14_startup_aic_commands"][-1]["site"], "0x7098")
            self.assertEqual(case["callback_pointer"], "0x6c95")

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
