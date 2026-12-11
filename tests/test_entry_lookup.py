"""Exercise source, relocated and unreferenced entry lookups."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import unittest

from tests import _paths
from entry_lookup import EntryLookupError, contract_coverage, evidence, lookup, main


class EntryLookup(unittest.TestCase):
    def test_runtime_thumb_pointer_resolves_to_copied_source(self):
        row = lookup(0x200C95)
        self.assertEqual((row["source_entry"], row["runtime_alias"], row["isa"]), ("0xb124", "0x200c94", "thumb"))
        self.assertEqual(row["containing_instruction_span"]["end"], "0xb17c")
        self.assertEqual([r["site"] for r in row["direct_incoming_transfers"]], ["0x6b36"])
        self.assertIn("R2 source pointer", row["contract"]["inputs"])

    def test_normal_arm_entry_can_have_a_contract_without_an_incoming_call(self):
        row = lookup(0x8CFC)
        self.assertEqual(row["isa"], "arm")
        self.assertEqual(row["direct_incoming_transfers"], [])
        self.assertIn("no_incoming_reference", row["entry_status"])
        self.assertTrue(row["numeric_contract"]["inputs"])

    def test_control_entry_json_carries_audited_evidence(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main(["0x4d38", "--json"])
        row = json.loads(output.getvalue())
        self.assertEqual(row["source_entry"], "0x4d38")
        self.assertEqual([r["site"] for r in row["direct_incoming_transfers"]], ["0x525e"])
        self.assertIn("docs/SCALAR_TELEMETRY_REVIEW.md", row["contract"]["evidence"])
        self.assertIn("0x8574", row["catalog_call_targets"])

    def test_every_recorded_source_entry_has_a_structured_row(self):
        coverage = contract_coverage()
        self.assertEqual(coverage["known_source_entries"],
                         coverage["structured_contracts"] + coverage["entries_without_structured_contract"])
        self.assertEqual(coverage["missing_structured_contracts"], [])
        sources = evidence()
        rows = [row for name in coverage["artifact_counts"] for row in sources[Path(name).stem]["entries"]]
        for row in rows:
            with self.subTest(entry=row["entry"]):
                self.assertTrue(all(row[k] for k in ("inputs", "outputs", "side_effects", "evidence", "limits")))
                result = lookup(int(row["entry"], 0))
                self.assertTrue(result["assurance"] and result["contract"]["confidence"])
                self.assertTrue("callees" in row or "callee_evidence" in row)
                for path in row["evidence"]:
                    filename = path.split("#", 1)[0].split(":", 1)[0]
                    self.assertTrue((_paths.ROOT / filename).exists(), path)

        output = io.StringIO()
        with redirect_stdout(output):
            main(["--coverage", "--json"])
        self.assertEqual(json.loads(output.getvalue()), coverage)

    def test_internal_instruction_and_isa_mismatch_explain_queries(self):
        with self.assertRaisesRegex(EntryLookupError, "0x4d38"):
            lookup(0x4E82)
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            main(["0x8cfd"])
        self.assertEqual(error.exception.code, 1)
        self.assertIn("Thumb pointer bit for an ARM entry", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
