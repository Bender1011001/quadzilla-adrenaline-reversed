"""Check original exception mode changes, saved state, and stack depths."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_arm_exception_frames import audit


class ArmExceptionFrames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/arm_exception_frames.json").read_bytes())

    def test_startup_unmasks_before_separating_the_stacks(self):
        self.assertEqual(self.report["original_reset_stack_order"], [
            {"site": "0x406c", "mode_control": "0xd2", "sp": "0x204000"},
            {"site": "0x4070", "mode_control": "0x13", "sp": "0x204000"},
            {"site": "0x4074", "mode_control": "0x13", "sp": "0x203fa0"},
        ])

    def test_banked_stack_and_return_paths(self):
        cases = {(c["kind"], c["source"]): c for c in self.report["cases"]}
        self.assertEqual(sum(c["return_to_supervisor_verified"] for c in cases.values()), 8)
        pio, tc2 = cases["irq", 2], cases["irq", 14]
        self.assertEqual((pio["handler"], pio["callback"]["cpsr_control"]), ("0x7449", "0x33"))
        self.assertEqual(pio["stack"]["irq"]["maximum_stack_depth"], 12)
        self.assertEqual(pio["stack"]["supervisor"]["maximum_stack_depth"], 28)
        self.assertEqual(tc2["stack"]["supervisor"]["maximum_stack_depth"], 40)
        self.assertEqual([w["site"] for w in pio["aic_writes"]], ["0x40ac", "0x40cc"])
        fiq = cases["fiq", "spurious"]
        self.assertEqual((fiq["callback"]["cpsr_control"], fiq["aic_writes"]), ("0xf3", []))
        self.assertEqual((cases["irq", 1]["stop_pc"], cases["fiq", 0]["stop_pc"]), ("0x40e4", "0x40e0"))
        self.assertEqual([w["site"] for w in cases["irq", 1]["aic_writes"]], ["0x40ac"])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
