"""Protect the distinction between receive completion and transmit progress."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_spi_status_ownership import audit, receive_counter_context


class SPIStatusOwnership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/spi_status_ownership.json").read_bytes())
        cls.cases = {c["scenario"]: c for c in cls.report["cases"]}

    def test_ordinary_receive_counter_has_separate_writer(self):
        ctx = self.report["receive_counter_context"]
        self.assertEqual(ctx, receive_counter_context())
        self.assertEqual((ctx["ordinary_address"], ctx["store"]), ("0xfffe0104", "0x6bc2"))
        self.assertEqual(ctx["known_direct_calls"], ["0x57cc", "0x5a7c"])

    def test_output_can_use_receive_completion_with_transmit_pending(self):
        for name, remaining in (("transmit_pending", 9), ("transmit_drained", 0)):
            case = self.cases[name]
            self.assertEqual([c["output_state"] for c in case["cycles"]], [1, 1, 2, 5, 1])
            self.assertEqual(case["pa9_clear"]["rx_buffer"], "0x2005c4")
            self.assertTrue(case["pa9_clear"]["endrx"])
            self.assertEqual(case["pa9_clear"]["tx_remaining"], remaining)

    def test_new_receive_clears_old_completion_before_output(self):
        case = self.cases["new_rxb1"]
        rearmed, completed = case["cycles"][-2:]
        self.assertEqual((rearmed["receive_state"], rearmed["output_state"]), (2, 5))
        self.assertEqual(rearmed["events"][-1]["status"], "0x0")
        self.assertEqual(rearmed["clock_after"], {"shifts": 14, "rx_completed": "0x200ab4"})
        self.assertEqual(completed["output_state"], 1)
        self.assertEqual(case["pa9_clear"]["rx_buffer"], "0x200ab4")
        self.assertEqual(case["pa9_clear"]["tx_remaining"], 4)
        self.assertEqual([e["event"] for e in completed["events"]],
                         ["status", "arm_transmit", "status", "pa9_clear"])

    def test_replay_with_original_image(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
