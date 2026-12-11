"""Pin consumer widths and conditional values for the code-address-like windows."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from emulate_code_address_windows import audit


class CodeAddressWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((ROOT / "audit/data/code_address_window_consumers.json").read_bytes())
        cls.windows = {row["source"]: row for row in cls.report["windows"]}

    def test_response_path_uses_aligned_float_words(self):
        row = self.windows["0x5676"]
        self.assertEqual((row["bytes_le"], row["apparent_word"]), ("c7420000", "0x42c7"))
        zero, nonzero = row["consumer_evidence"]["cases"]
        self.assertEqual([(load["address"], load["size"], load["value"]) for load in zero["loads"]],
                         [("0x5674", 4, "0x42c7fae1"), ("0x5678", 4, "0x42c80000")])
        self.assertEqual(nonzero["loads"], zero["loads"][1:])
        self.assertEqual((zero["denominator_bits"], zero["appended_sample"], zero["aid147_bytes"]),
                         ("0x0", 9999, [56, 1]))
        self.assertEqual((nonzero["appended_sample"], nonzero["aid147_bytes"]), (730, [22, 0]))

    def test_four_cells_used_after_each_vector_case(self):
        row = self.windows["0x96fa"]
        self.assertEqual((row["bytes_le"], row["apparent_word"]), ("5f640000", "0x645f"))
        equal, different = row["consumer_evidence"]["cases"]
        self.assertEqual((equal["scratch_word_writes"], different["scratch_word_writes"]), (0, 37))
        for case, signed_values in ((equal, [95, 100, 0, 0]), (different, [0, -22, 52, 16])):
            self.assertEqual([(c["row"], c["column"]) for c in case["cells"]],
                             [(0, 18), (0, 19), (1, 0), (1, 1)])
            self.assertEqual([c["load"] for c in case["cells"]],
                             [{"address": hex(address), "size": 1} for address in range(0x200012, 0x200016)])
            self.assertEqual([c["signed_at_load"] for c in case["cells"]], signed_values)
        self.assertEqual(equal["cells"][1]["scalar_r0"], different["cells"][1]["scalar_r0"])

    def test_relocated_flash_constants_and_conditional_stores(self):
        row = self.windows["0xb185"]
        self.assertEqual((row["bytes_le"], row["apparent_word"]), ("01490000", "0x4901"))
        evidence = row["consumer_evidence"]
        self.assertEqual(evidence["runtime_word_loads"], [
            {"site": "0x200c9a", "address": "0x200cf4", "size": 4, "value": "0x490100"},
            {"site": "0x200cc0", "address": "0x200cf8", "size": 4, "value": "0x3ff00"},
        ])
        equal, different = evidence["cases"]
        self.assertEqual(equal["synthetic_mmio_writes"], [])
        self.assertEqual([(w["address"], w["value"]) for w in different["synthetic_mmio_writes"]],
                         [("0xffffff60", "0x490100"), ("0xffffff64", "0x5a000001")])

    def test_exact_image_replay(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        self.assertEqual(audit(path.read_bytes()), self.report)


if __name__ == "__main__":
    unittest.main()
