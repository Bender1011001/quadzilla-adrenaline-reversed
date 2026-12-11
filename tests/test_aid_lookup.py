"""Regression checks for the distinction between profile, tune list and firmware."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest

from tests import _paths  # Adds tools/ to sys.path.
from aid_lookup import lookup, main, scalar_update, update_contracts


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

    def test_each_nondefault_handler_has_an_update_contract(self):
        dispatch, scalars, compounds = update_contracts()
        expected = {row["aid"] for row in dispatch["rows"] if not row["default_path"]}
        self.assertEqual(len(expected), 57)
        rows = {aid: scalar_update(row) for aid, row in scalars.items()} | compounds
        self.assertEqual(set(rows), expected)
        for aid, row in rows.items():
            with self.subTest(aid=aid):
                self.assertTrue(all(row.get(field) for field in ("source_bytes_read", "effect", "readback", "consumers")))
                for path in row["consumers"]:
                    self.assertTrue((_paths.ROOT / path).is_file(), path)

    def test_compound_and_width_differences_remain_visible(self):
        drive = lookup(226)["firmware"]
        self.assertIsNone(drive["response_address"])
        self.assertEqual(drive["update_contract"]["source_bytes_read"], 4)
        self.assertEqual([row["width"] for row in drive["update_contract"]["working"]], [1, 1, 4])
        curve = lookup(113)["firmware"]
        self.assertEqual((curve["wire_value_bytes"], curve["update_contract"]["source_bytes_read"]), (2, 1))
        self.assertIn("retains the upper readback byte", curve["update_contract"]["readback"])

    def test_invalid_aid_exits_with_a_usage_error(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            main(["256"])
        self.assertEqual(error.exception.code, 2)
        self.assertIn("256 is outside 0 to 255", stderr.getvalue())

    def test_app_write_sources_match_the_57_handler_inventory(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            main(["--app-sources", "--json"])
        report = json.loads(stdout.getvalue())
        groups = report["aids_by_app_write_source"]
        self.assertEqual(len(groups["custom_tuning"]), 43)
        self.assertEqual(groups["settings"], [81, 146, 150, 152, 153, 154, 226])
        self.assertEqual(groups["power_level"], [9])
        self.assertEqual(groups["factory_default"], [24])
        self.assertEqual(report["handlers_without_identified_app_write_source"], [10, 64, 80, 82, 151])
        self.assertEqual(sum(map(len, groups.values())) + 5, report["non_default_handler_count"])
        self.assertEqual(lookup(226)["app_write_sources"], ["settings"])
        self.assertEqual(lookup(24)["app_write_sources"], ["factory_default"])
        self.assertEqual(lookup(10)["app_write_sources"], [])


if __name__ == "__main__":
    unittest.main()
