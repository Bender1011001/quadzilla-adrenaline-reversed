"""Regression checks for the distinction between profile, tune list and firmware."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest

from tests import _paths  # Adds tools/ to sys.path.
from aid_lookup import lookup, main


class AidLookup(unittest.TestCase):
    def test_json_reports_profile_and_firmware_limits_separately(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            main(["85", "--json"])
        row = json.loads(stdout.getvalue())
        self.assertTrue(row["listed_for_custom_tuning"])
        self.assertEqual((row["profile"]["minValue"], row["profile"]["maxValue"]), (1200, 2200))
        contract = row["firmware"]["scalar_contract"]
        self.assertEqual((contract["minimum"], contract["maximum"]), (800, 2200))
        self.assertEqual(row["firmware"]["wire_value_bytes"], 2)
        self.assertEqual(row["firmware"]["staging_address"], contract["staging"])
        self.assertEqual(row["firmware"]["response_address"], contract["echo"])

    def test_tune_listing_and_local_handler_are_independent(self):
        elsewhere = lookup(226)
        self.assertEqual(elsewhere["profile"]["section"], "setting")
        self.assertIsNone(elsewhere["firmware"]["wire_value_bytes"])
        unlisted = lookup(151)
        self.assertIsNone(unlisted["profile"])
        for row in (elsewhere, unlisted):
            self.assertFalse(row["listed_for_custom_tuning"])
            self.assertFalse(row["firmware"]["default_handler"])
            self.assertTrue((_paths.ROOT / row["firmware"]["handler_review"]).is_file())

    def test_outside_pointer_table_is_not_reported_as_storage(self):
        firmware = lookup(255)["firmware"]
        self.assertFalse(firmware["pointer_slot_in_bounds"])
        self.assertIsNone(firmware["staging_address"])
        self.assertIsNone(firmware["response_address"])

    def test_invalid_aid_exits_with_a_usage_error(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            main(["256"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("256 is outside 0 to 255", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
