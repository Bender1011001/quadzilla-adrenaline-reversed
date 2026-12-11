"""Check ordinary request framing and completion-dependent TX readiness."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_usart_request_turnaround import audit


class UsartRequestTurnaround(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/usart_request_turnaround.json").read_bytes())

    def test_normal_endtx_restores_tx_ready_on_callback_102(self):
        complete, comparison = self.report["cases"]
        for case, expected in ((complete, [9, 7, 9]), (comparison, [9, 7, 7])):
            sequence = [e for e in case["events"] if e["step"] == "foreground_schedule"]
            self.assertEqual([e["return"] for e in sequence], expected)
            self.assertEqual(sequence[0]["tx_frame"], "53090013")
            self.assertEqual(sequence[1]["request_queued"], 1)
            checks = {e["callback_number"]: e["tx_ready"] for e in case["events"] if e["step"] == "tc2"}
            self.assertEqual(checks, {1: 0, 101: 0, 102: int(case["endtx_pdc_enabled"])})
        self.assertEqual(complete["events"][-1]["tx_frame"], "53090013")

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
