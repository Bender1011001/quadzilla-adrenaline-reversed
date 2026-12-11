"""Exercise source, relocated and unreferenced entry lookups."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest

from tests import _paths
from entry_lookup import EntryLookupError, lookup, main


class EntryLookup(unittest.TestCase):
    def test_runtime_thumb_pointer_resolves_to_copied_source(self):
        row = lookup(0x200C95)
        self.assertEqual((row["source_entry"], row["runtime_alias"], row["isa"]), ("0xb124", "0x200c94", "thumb"))
        self.assertEqual(row["containing_instruction_span"]["end"], "0xb17c")
        self.assertEqual([r["site"] for r in row["direct_incoming_transfers"]], ["0x6b36"])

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
        self.assertTrue((_paths.ROOT / "docs/SCALAR_TELEMETRY_REVIEW.md").is_file())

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
