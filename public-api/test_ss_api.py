import json
import os
import tempfile
import unittest
from unittest import mock

import ss_api


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        targets = os.path.join(self.dir.name, "targets.json")
        with open(targets, "w") as f:
            json.dump({"sandbox": {"sheets": {"Test": 111}}, "live": {}}, f)
        for name, value in (("TARGETS", targets), ("LOGS", os.path.join(self.dir.name, "logs"))):
            patch = mock.patch.object(ss_api, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.client = ss_api.Client(token="test")
        self.calls = []
        self.client._call = lambda method, path, body=None: self.calls.append((method, path)) or {}

    def test_unlisted_sheet_is_refused_before_any_request(self):
        with self.assertRaises(ss_api.Refused):
            self.client.write("PUT", "/sheets/222/rows", [])
        self.assertEqual(self.calls, [])

    def test_row_move_to_unlisted_sheet_is_refused(self):
        with self.assertRaises(ss_api.Refused):
            self.client.write("POST", "/sheets/111/rows/move", {"to": {"sheetId": 222}})
        self.assertEqual(self.calls, [])

    def test_listed_sheet_is_backed_up_then_written(self):
        self.client.write("PUT", "/sheets/111/rows", [], rows=1)
        self.assertEqual([m for m, _ in self.calls], ["GET", "PUT"])
        self.assertEqual(len(os.listdir(os.path.join(ss_api.LOGS, "backups"))), 1)

    def test_region_picks_the_api_host(self):
        for region, host in (("", "api.smartsheet.com"), ("EU", "api.smartsheet.eu"), ("au", "api.smartsheet.au"), ("gov", "api.smartsheetgov.com")):
            with mock.patch.dict(os.environ, {"SS_REGION": region}):
                self.assertEqual(ss_api.api_base(), f"https://{host}/2.0")
        with mock.patch.dict(os.environ, {"SS_REGION": "mars"}), self.assertRaises(ss_api.Refused):
            ss_api.Client(token="test")


if __name__ == "__main__":
    unittest.main()
