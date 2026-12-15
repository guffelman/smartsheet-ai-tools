import json
import os
import subprocess
import unittest
from unittest import mock

from ss_web import Refused, WebApp, WebError, web_host


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.app = WebApp("test", allowed_sheets=[111])
        self.calls = []

        def fetch(method, path, body=None):
            self.calls.append((method, path))
            return {"serverStatus": True, "errorCode": 0, "data": {"workflows": [{"id": 1}]}}

        self.app._fetch = fetch

    def test_writes_outside_the_allowlist_make_no_request(self):
        for write in (lambda: self.app.save_workflow({"sheetID": 222}),
                      lambda: self.app.delete_workflow(222, 1),
                      lambda: self.app.create_form(222),
                      lambda: self.app.create_collection(333, "x")):
            with self.assertRaises(Refused):
                write()
        self.assertEqual(self.calls, [])

    def test_workflow_must_be_on_the_named_sheet(self):
        with self.assertRaises(Refused):
            self.app.delete_workflow(111, 99)
        self.assertEqual(len(self.calls), 1)

    def test_replacing_a_workflow_from_another_sheet_is_refused(self):
        with self.assertRaises(Refused):
            self.app.save_workflow({"sheetID": 111, "id": 99})
        self.assertFalse([p for _, p in self.calls if "SaveWorkflow" in p])
        self.app.save_workflow({"sheetID": 111, "id": 1})

    def test_webop_refuses_other_writes_and_conflicting_sheets(self):
        for action, body in (("DeleteWorkflow", {"sheetID": 111, "workflowID": 99}),
                             ("SaveWorkflow", {"sheetID": 111, "workflow": {"sheetID": 222}})):
            with self.assertRaises(Refused):
                self.app.webop(action, body)
        self.assertEqual(self.calls, [])

    def test_allowed_sheet_can_be_saved(self):
        self.app.save_workflow({"sheetID": 111})
        self.assertIn("formAction=SaveWorkflow", self.calls[0][1])

    def test_region_picks_the_web_host(self):
        for region, host in (("", "app.smartsheet.com"), ("EU", "app.smartsheet.eu"), ("au", "app.smartsheet.au"), ("gov", "app.smartsheetgov.com")):
            with mock.patch.dict(os.environ, {"SS_REGION": region}):
                self.assertEqual(web_host(), host)
        with mock.patch.dict(os.environ, {"SS_REGION": "mars"}), self.assertRaises(WebError):
            web_host()

    def test_a_closed_session_is_an_error_and_never_launches_a_browser(self):
        ran = []

        def run(argv, **kw):
            ran.append(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"success": True, "data": {"sessions": ["other"]}}), "")
        with mock.patch.object(subprocess, "run", run):
            app = WebApp("test")
            for call in (app.version, lambda: app.workflows(111)):
                with self.assertRaises(WebError):
                    call()
        self.assertFalse([a for a in ran if "eval" in a])

    def test_rest_calls_send_a_trace_id(self):
        app, sent = WebApp("test"), []

        def run(js, timeout):
            sent.append(js)
            return subprocess.CompletedProcess([], 0, json.dumps(json.dumps({"status": 200, "text": json.dumps({"columns": []})})), "")
        app._eval = run
        app.grid_columns(111)
        self.assertIn("if (path.startsWith('/2.0/')) init.headers['x-smar-trace-id'] = crypto.randomUUID();", sent[0])


if __name__ == "__main__":
    unittest.main()
