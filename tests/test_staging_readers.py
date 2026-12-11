"""Check staging reader scope, the indexed dispatcher loads and normal Build Date reply."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import unittest

from tests._paths import ROOT

sys.path.insert(0, str(ROOT / "audit/tools"))
from audit_staging_readers import audit
from emulate_hidden_setting_readbacks import HiddenReplay


class StagingReaders(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((ROOT / "audit/data/ordinary_staging_readers.json").read_bytes())

    def test_dispatcher_and_two_other_uses(self):
        self.assertEqual(self.report["footprint_bytes"], 192)
        broad = self.report["broad_thumb"]
        dispatcher = self.report["ordinary_dispatcher"]
        self.assertEqual(broad["matching_reads"], dispatcher["matching_reads"])
        self.assertEqual(len(dispatcher["matching_reads"]), 81)
        self.assertEqual(broad["counts"]["unresolved"], 150)
        self.assertEqual(self.report["broad_thumb_matches_outside_dispatcher"], [])
        self.assertEqual([r["site"] for r in self.report["dispatcher_index_contexts"]], ["0x607c", "0x6088"])
        self.assertEqual(self.report["confirmed_arm_numeric_status_read"]["address"], "0x200af8")
        self.assertEqual(self.report["response_slot_inside_footprint"]["startup_value"], 20180802)

    def test_exact_image_reader_inventory(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        self.assertEqual(audit(path.read_bytes()), self.report)

    def test_original_build_date_response(self):
        path = Path(os.environ.get("QUADZILLA_AUDIT_IMAGE", ROOT / "firmware_v2.8.4HF.bin"))
        if not path.is_file():
            self.skipTest("Supply the original image through QUADZILLA_AUDIT_IMAGE.")
        if importlib.util.find_spec("unicorn") is None:
            self.skipTest("Install Unicorn 2.1.4 for the original-byte replay.")
        response = self.report["response_slot_inside_footprint"]
        replay = HiddenReplay(path.read_bytes())
        value = replay.request(response["aid"], response["width"], int(response["start"], 0))
        self.assertEqual(int.from_bytes(bytes(value), "little"), response["startup_value"])
