"""Check receive filters against the initialized commands and software matcher."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_mcp2515_receive_filters import audit


class Mcp2515ReceiveFilters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/mcp2515_receive_filters.json").read_bytes())

    def test_rx0_checks_identifier_and_ignores_data_bytes(self):
        self.assertEqual(self.report["rxb0_standard_data_identifiers"], ["0x7ff", "0x100"])
        self.assertEqual(self.report["masks"][0]["standard_id_mask"], 0x7FF)
        self.assertEqual(self.report["masks"][0]["standard_data_mask"], [0, 0])
        self.assertFalse(self.report["rxb0_to_rxb1_rollover_enabled"])

    def test_rx1_zero_id_mask_retains_both_frame_formats(self):
        self.assertEqual(self.report["masks"][1]["bytes"], "00000000")
        by_id = {row["identifier"]: row for row in self.report["rxb1_software_comparisons"]}
        self.assertEqual(len(by_id), 9)
        self.assertEqual(by_id["0x112"]["format_matching_filter_numbers"], [5])
        self.assertEqual(by_id["0x18fef600"]["format_matching_filter_numbers"], [2, 3, 4])
        self.assertFalse(any(row["identifier"] == "0x18fef600" for row in self.report["filters"]))

    def test_receive_opcode_and_explicit_clear_are_both_accounted_for(self):
        self.assertTrue(self.report["read_rx_buffer_clears_corresponding_flag_on_cs_high"])
        for row, receive, clear in zip(self.report["receive_and_explicit_clear_commands"],
                                       ("92", "94"), ("052c0100", "052c0200"), strict=True):
            self.assertTrue(row["read"]["command_hex"].startswith(receive))
            self.assertEqual(row["explicit_flag_clear"]["command_hex"], clear)

    def test_exact_image_reproduction(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
