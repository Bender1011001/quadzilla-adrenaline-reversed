"""Preserve the startup comparison through the scalar and CAN output paths."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_startup_scalar_output import audit


class StartupScalarOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/startup_scalar_output.json").read_bytes())
        cls.cases = {(c["settings_supplied"], c["vector_comparison"]): c for c in cls.report["cases"]}

    def test_ordinary_update_and_completed_captures_reach_changed_cells(self):
        same = self.cases[True, "equal"]
        changed = self.cases[True, "different"]
        self.assertEqual((same["lookup_stores_before_dispatcher"], changed["lookup_stores_before_dispatcher"]), (0, 37))
        self.assertEqual(same["initial_scalar_sha256"], changed["initial_scalar_sha256"])
        self.assertNotEqual(changed["initial_scalar_sha256"], changed["final_scalar_sha256"])
        for case, values in ((same, [95, 100, 0, 0]), (changed, [0, -22, 52, 16])):
            self.assertEqual(len(case["cycles"]), 34)
            cycles = {row["name"]: row for row in case["cycles"]}
            self.assertIsNone(cycles["first_cycle"]["table_load"])
            self.assertEqual(cycles["coolant"]["receive_status"], 1)
            self.assertEqual(cycles["coolant"]["scalar"]["selector"], 50)
            watched = [cycles[name] for name in ("pedal_96", "pedal_100", "pedal_0", "pedal_6")]
            self.assertEqual([row["table_load"] for row in watched],
                             [hex(a) for a in (0x200012, 0x200013, 0x200014, 0x200015)])
            self.assertEqual([row["scalar"]["read"]["sign_extended"] for row in watched], values)
            self.assertEqual(cycles["pedal_100"]["timing"], 1445)

    def test_txb2_timing_differs_while_earlier_readback_is_same(self):
        for branch, timing, load, aid149 in (("equal", 2085, "2508", 1628), ("different", 1983, "bf07", 1549)):
            cycles = {row["name"]: row for row in self.cases[True, branch]["cycles"]}
            earlier, staged = cycles["pedal_6"], cycles["txb2_load"]
            self.assertEqual((earlier["timing"], earlier["aid149_buffer"]), (timing, 1171))
            self.assertEqual(staged["end"]["response_source"], "computed")
            self.assertEqual(staged["aid149_buffer"], aid149)
            self.assertEqual(staged["txb2"]["spi_data"], f"4562071122{load}401f")
            self.assertEqual(staged["txb2"]["timing_d4_d5"], timing)
            self.assertIn({"event": "clear_pa9", "site": "0x5730"}, cycles["tx_request"]["events"])

    def test_no_settings_is_a_negative_control(self):
        equal, different = (self.cases[False, branch]["cycles"] for branch in ("equal", "different"))
        self.assertTrue(all(c["table_load"] is None and "txb2" not in c for c in equal + different))
        self.assertEqual([c["timing"] for c in equal], [c["timing"] for c in different])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
