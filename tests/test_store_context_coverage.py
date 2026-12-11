"""Keep normal-call findings separate from open store obligations."""
import json
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_store_context_coverage import audit


class StoreContextCoverage(unittest.TestCase):
    def test_every_site_has_an_evidence_row(self):
        doc = audit()
        artifact = json.loads((ROOT / "audit/data/store_context_coverage.json").read_bytes())
        self.assertEqual(doc, artifact)
        self.assertEqual(doc["inventory_sites"], len(doc["evidence_by_site"]))
        self.assertEqual(doc["inventory_sites"], 1063)
        self.assertEqual(doc["broad_fixed_or_stack_sites"], 942)
        self.assertEqual(doc["broad_unresolved_with_scoped_contracts"], 96)
        self.assertEqual(doc["arm_and_template_sites_with_scoped_contracts"], 24)
        self.assertEqual(doc["no_contextual_global_bound"], ["0x7d6c"])

    def test_capture_percent_overlap_includes_initialization(self):
        doc = audit()
        rows = doc["overlap_candidates_under_recorded_contexts"]
        self.assertEqual([row["site"] for row in rows], ["0x5b22", "0x853c"])
        self.assertEqual(rows[1]["overlapping_destination_intervals"],
                         [{"start": "0x200000", "end_exclusive": "0x2008a0"}])
        self.assertFalse(doc["separate_bounded_witnesses"][0]["overlaps_within_that_scope"])

    def test_queue_byte_query_excludes_neighboring_writes(self):
        for address in (0x2007D2, 0x2007DB, 0x2007E0):
            with self.subTest(address=hex(address)):
                doc = audit(target=address, width=1)
                hits = [row["site"] for row in doc["overlap_candidates_under_recorded_contexts"]]
                self.assertEqual(hits, ["0x7e56", "0x853c"])
        with self.assertRaisesRegex(ValueError, "aligned"):
            audit(target=0x2007D2, width=4)

    def test_aic_tc2_slot_and_unwritten_slot_31(self):
        source_14 = audit(target=0xFFFFF0B8)
        self.assertEqual([row["site"] for row in source_14["overlap_candidates_under_recorded_contexts"]],
                         ["0x41aa", "0x708e"])
        source_31 = audit(target=0xFFFFF0FC)
        self.assertEqual(source_31["overlap_candidates_under_recorded_contexts"], [])
        self.assertEqual(source_31["no_contextual_global_bound"], ["0x7d6c"])


if __name__ == "__main__":
    unittest.main()
