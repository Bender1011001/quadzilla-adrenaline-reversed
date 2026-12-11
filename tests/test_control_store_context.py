"""Check the filter, control and vector destination contracts."""
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_control_store_context import audit


class ControlStoreContext(unittest.TestCase):
    def setUp(self):
        self.artifact = json.loads((ROOT / "audit/data/control_store_context.json").read_bytes())
        self.stores = {row["site"]: row for row in self.artifact["stores"]}

    def test_shift_sites_use_the_caller_bases_and_final_slot(self):
        self.assertEqual(len(self.stores), 14)
        for shift, append, calls in (("0x41fc", "0x4208", ("0x425a", "0x4284", "0x42b0", "0x42dc")),
                                     ("0x465c", "0x4668", ("0x5574",)),
                                     ("0x4680", "0x468c", ("0x54da",))):
            bases = sorted(int(self.artifact["filter_call_bases"][site], 0) for site in calls)
            self.assertEqual(self.stores[shift]["addresses"], [hex(a + 4*i) for a in bases for i in range(31)])
            self.assertEqual(self.stores[append]["addresses"], [hex(a + 124) for a in bases])

    def test_score_bound_is_conditional_and_division_keeps_the_caller_frame(self):
        score = self.stores["0x476c"]
        self.assertEqual(score["kind"], "conditional-stack-offset-set")
        self.assertEqual(score["entry_sp_offsets"], list(range(-36, -30)))
        self.assertTrue(any("selector" in condition for condition in score["conditions"]))
        self.assertEqual(self.stores["0x5156"]["entry_sp_offsets"], [-40])
        self.assertEqual(self.stores["0x5176"]["entry_sp_offsets"], [-39])

    def test_image_replays_when_available(self):
        image = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not image.is_file():
            self.skipTest("exact V2.8.4HF image is not distributed")
        self.assertEqual(audit(image.read_bytes()), self.artifact)


if __name__ == "__main__":
    unittest.main()
