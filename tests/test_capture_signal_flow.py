"""Check vehicle-side capture and the iQuad evidence for the exact image."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_capture_signal_flow import audit


class CaptureSignalFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.flow, cls.readback = [
            json.loads((ROOT / "audit/data" / name).read_bytes())
            for name in ("capture_signal_flow.json", "capture_signal_readback.json")
        ]

    def test_request_matches_and_parser_identifier_limits(self):
        self.assertEqual(self.flow["raw_sha256"], self.readback["raw_sha256"])
        requests = self.flow["requests"]
        self.assertEqual({r["requested_pgn"] for r in requests},
                         {"0xf003", "0xfeee", "0xfeef", "0xfef1", "0xfef5", "0xfef6", "0xfef7"})
        self.assertEqual(len(requests), 7)
        matches = {row["identifier"]: row for row in self.flow["rxb1_comparisons"]}
        self.assertEqual(set(matches) - {r["parser_identifier"] for r in requests}, {"0x112", "0x1a5aa5a5"})
        self.assertEqual(matches["0x112"]["compared_identifier_bytes"], 2)
        self.assertEqual(matches["0x1a5aa5a5"]["identifier_fields"]["extended_data_page"], 1)
        for request in requests:
            identity = matches[request["parser_identifier"]]["identifier_fields"]
            self.assertEqual(identity["source_address"], request["request_fields"]["destination_address"])
            self.assertEqual(identity["pgn"], request["requested_pgn"])
        self.assertEqual(self.flow["rxb0"]["configured_standard_filters"], ["0x7ff", "0x100"])
        self.assertFalse(self.flow["rxb0"]["identifier_available_to_data_only_parser"])

    def test_distinct_vehicle_speed_pedal_rpm_and_load(self):
        links = {row["aid"]: row for row in self.flow["response_links"]}
        self.assertEqual(set(links), {1, 3, 4, 5, 6, 7, 8, 12, 78, 84, 148, 149})
        for aid, (source, response) in {
            4: ("0x2005d9", "0x200bbf"), 5: ("0x2005f0", "0x200bc0"),
            7: ("0x2005e4", "0x200bc2"), 8: ("0x2005d7", "0x200bc3"),
            78: ("0x2005ec", "0x200bcb"),
        }.items():
            self.assertEqual(links[aid]["capture_dependencies"][0]["address"], source)
            self.assertEqual(links[aid]["response"], response)
        tx = self.flow["txb2"]
        self.assertEqual((tx["identifier"], tx["dlc"]), ("0x100", 8))
        self.assertEqual(len(set(tx["data_store_sites"])), 8)

    def test_retained_speed_and_independent_readback(self):
        cases = self.readback["cases"]
        self.assertEqual(self.readback["case_count"], len(cases))
        self.assertEqual(len(cases), 24)
        self.assertEqual({r["site"] for c in cases for r in c["early_speed_reads"]}, {"0x529c", "0x549c"})
        for case in cases:
            gauges = case["readback"]
            self.assertEqual(gauges["5"], min(case["pedal_byte"] * 4 // 10, 100))
            self.assertEqual(gauges["78"], case["rpm_source_word"] // 4)
            self.assertEqual(case["scorer_args"], [gauges["78"], gauges["8"]])
            for read in case["early_speed_reads"]:
                self.assertEqual(read["response"], case["prior_speed_response"])
        example = next(c for c in cases if c["captured_speed_high_byte"] == 96
                       and c["circumference_f32_bits"] == "0x42bf3333" and c["prior_speed_response"] == 31)
        self.assertEqual(example["readback"], {"5": 0, "8": 58, "78": 2000})
        self.assertEqual(len(example["early_speed_reads"]), 2)

    def test_timing_word_can_be_replaced_before_output(self):
        rows = self.readback["timing_writer_cases"]
        self.assertEqual(len(rows), 3)
        actual = [(c["warmup_enabled"], c["curve_scaling_taken"], c["final_word"],
                   [w["site"] for w in c["timing_word_stores"]]) for c in rows]
        self.assertEqual(actual, [(False, False, 1024, ["0x5278"]),
                                  (True, True, 1200, ["0x5278", "0x4cc2"]),
                                  (True, False, 1200, ["0x5278", "0x4cc2"])])

    def test_source_identity_required(self):
        with self.assertRaisesRegex(ValueError, "exact 32,000-byte"):
            audit(b"")

    def test_reproduce_static_report_with_source(self):
        self.assertEqual(audit(self.image()), self.flow)

    def test_reproduce_original_byte_report_with_source(self):
        source = self.image()
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        from emulate_capture_signal_readback import audit as replay
        self.assertEqual(replay(source), self.readback)

    def image(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        return path.read_bytes()


if __name__ == "__main__":
    unittest.main()
