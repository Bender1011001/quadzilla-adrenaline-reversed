"""Verify warmup configuration provenance and retained readiness evidence."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_warmup_control import audit


class WarmupControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/warmup_control.json").read_bytes())
        cls.cases = {c["name"]: c for c in cls.report["cases"]}

    def test_initializer_overlap_and_mirror(self):
        window = self.report["window"]
        self.assertEqual((window["discovery"]["value"], window["initialized_bytes"]), ("0x8c00", "008c0000"))
        self.assertEqual([row["writers"][0] for row in window["components"]],
                         ["0x6294", "0x62b0", "0x631c", "0x6330"])
        self.assertEqual(self.report["startup_with_supplied_saved_config"]["startup_mirror"], [1, 160, 11, 22])
        for stage in ("readbacks_before", "readbacks_after", "readbacks_after_restore"):
            self.assertEqual(self.report[stage]["154"], {"length": 0, "outstanding": 1, "value": []})
        self.assertEqual(self.report["readbacks_after"]["79"]["value"], [0, 140])
        self.assertEqual(self.report["readbacks_after_restore"]["79"]["value"], [1, 160])

    def test_cold_update_before_and_after_reset(self):
        warmup_enabled = self.cases["enable_at_cold_coolant"]
        reset = self.cases["cold_after_reset"]
        self.assertEqual(warmup_enabled["warmup_working_bytes"], reset["warmup_working_bytes"])
        self.assertTrue(warmup_enabled["tc0_write_admitted"])
        self.assertFalse(reset["tc0_write_admitted"])
        self.assertEqual((warmup_enabled["reported_aid9"], reset["reported_aid9"]), (5, 0xE4))

    def test_live_limit_cached_edge_and_reload(self):
        between = self.cases["raise_live_limit_past_cached_limit"]
        self.assertEqual(between["warmup_working_bytes"], [1, 180])
        self.assertEqual(between["latch"], [140, 1, 0, 1])
        self.assertEqual([w["site"] for w in between["timing_source_writes"]], ["0x5278", "0x4cc2"])
        self.assertEqual(self.cases["meet_live_limit_at_boost_gate"]["boost_working_word"], 15)
        self.assertFalse(self.cases["meet_live_limit_at_boost_gate"]["tc0_write_admitted"])
        self.assertTrue(self.cases["cool_again_ready_retained"]["scalar_sample_read"])
        self.assertEqual(self.cases["cool_after_explicit_reset"]["latch"], [180, 0, 0, 0])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
