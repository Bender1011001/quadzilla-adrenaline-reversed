"""Verify timer fields, pad routing and the conditional timing report."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_timer_pin_signal_flow import audit, decode_mode


class TimerPinSignalFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/timer_pin_signal_flow.json").read_bytes())

    def test_waveform_bits(self):
        tc0 = decode_mode(0x980C0)
        tc2 = decode_mode(0xC000)
        self.assertTrue(tc0["waveform"])
        self.assertTrue(tc0["stop_at_rc"] and tc0["disable_at_rc"])
        self.assertEqual((tc0["ra_action"], tc0["rc_action"], tc0["software_trigger_action"]), (1, 2, 0))
        self.assertFalse(tc0["external_trigger_enabled"])
        self.assertTrue(tc2["waveform"])
        self.assertEqual((tc2["count_mode"], tc2["ra_action"], tc2["rc_action"]), (2, 0, 0))

    def test_routes_and_interrupt_enable_register(self):
        channels = self.report["channels"]
        self.assertEqual([(row["tioa_pin"], row["tioa_routed_to_pad"]) for row in channels],
                         [("PA0", True), ("PA15", True), ("PA26", False)])
        self.assertEqual([row["setup_writes"]["ier"]["address"] for row in channels],
                         ["0xfffa0024", "0xfffa0064", "0xfffa00a4"])
        self.assertTrue(all(row["setup_writes"]["ier"]["value"] == "0x10" for row in channels))
        self.assertEqual([row["address"] for row in self.report["pa30_trigger_writes"]],
                         ["0xfffa0040", "0xfffa0000"])

    def test_conditional_width_and_clock(self):
        probe = next(row for row in self.report["control_probes"] if row["r6"] == 1700 and row["write_observed"])
        self.assertEqual((probe["rc_low_16"], probe["high_ticks_if_triggered"]), (40803, 40800))
        self.assertEqual(self.report["timer_to_crystal_ratio"], "73/56")
        self.assertTrue(all(100 <= row["tc2_compare_interval_us"] < 101 for row in self.report["clock_cases"]))

    def test_source_report(self):
        image = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not image.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        self.assertEqual(audit(image.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
