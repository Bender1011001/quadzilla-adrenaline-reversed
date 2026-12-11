"""Verify cooldown paths, including the separate latch branch."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_turbo_timer_state import audit


class TurboTimerState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/turbo_timer_state.json").read_bytes())

    def test_entry_and_tc2_expiry(self):
        self.assertEqual([(c["main_state"], c["counter_limit"]) for c in self.report["entries"]],
                         [(0, 0), (2, 100000), (2, 6000000), (2, 100000)])
        self.assertEqual([(c["old_count"] - c["limit"], c["expired"]) for c in self.report["tc2_expiry"]],
                         [(0, False), (1, True)])

    def test_output_clear_and_latch_exit_order(self):
        by_name = {row["case"]: row for row in self.report["hold_decisions"]}
        self.assertEqual((by_name["pedal"]["main_state"], by_name["separate_latch_and_pedal"]["main_state"]),
                         (3, 2))
        self.assertEqual(by_name["separate_latch_elapsed"]["main_state"], 3)
        self.assertEqual(by_name["still_hot_clears_short_timer"]["cold_timer_expiry"], 0)
        self.assertEqual(by_name["at_or_below_target_with_short_timer_expired"]["main_state"], 3)
        for case in by_name.values():
            addresses = [w["address"] for w in case["gpio_commands"] if w["value"] == "0x1000000"]
            self.assertEqual(addresses, ["0xfffff430", "0xfffff434"] if case["main_state"] == 3 else ["0xfffff430"])

    def test_replay_with_exact_image(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
