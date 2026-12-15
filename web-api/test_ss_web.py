import unittest

from ss_web import Refused, WebApp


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


if __name__ == "__main__":
    unittest.main()
