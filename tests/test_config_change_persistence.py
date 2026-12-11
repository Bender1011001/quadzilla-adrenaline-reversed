"""Check scoped configuration restore and foreground change-flag evidence."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_config_change import audit


class ConfigChange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/config_change_persistence.json").read_bytes())

    def test_only_one_direct_path_into_the_copied_page_writer(self):
        evidence = self.report["static"]
        self.assertEqual(evidence["decoded_instruction_starts"], 8051)
        self.assertEqual([r["site"] for r in evidence["direct_references"] if r["target"] == "0x6b20"], ["0x7422"])
        self.assertEqual([r["site"] for r in evidence["direct_references"] if r["target"] == "0x200c94"], ["0x6b36"])
        self.assertEqual([r["site"] for r in evidence["exact_literal_uses"] if r["value"] == "0x10ff00"], ["0x5f16"])

    def test_update_flag_clears_but_settings_stay_in_working_ram(self):
        for case in self.report["cases"]:
            accepted = case["accepted_startup_source"]
            changed = case["ordinary_update_supplied"]
            stages = case["stages"]
            self.assertEqual((stages[0]["selector"], stages[0]["warmup"]),
                             (2, [0, 150]) if accepted else (0, [0, 140]))
            self.assertEqual([s["flag"] for s in stages], [0, int(changed), 0, 0, 0])
            self.assertEqual([s["state"] for s in stages], [1, 1, 0, 1, 1])
            self.assertTrue(case["saved_source_preserved"])
            self.assertEqual(case["restore_calls"], [{"site": "0x5f14", "before_dispatcher": True}])
            self.assertEqual(case["flash_command_stores"],
                             [{"site": "0x200d0c", "value": "0x5a00000f", "before_dispatcher": True}])
            if changed:
                self.assertEqual([(s["selector"], s["warmup"]) for s in stages[1:]], [(5, [1, 160])] * 4)
                self.assertEqual((case["flag_stores"][-1]["site"], case["flag_stores"][-1]["value"]), ("0x7932", 0))
            else:
                self.assertEqual(case["flag_stores"], [])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
