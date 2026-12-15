import contextlib
import datetime
import io
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE] + [os.path.join(os.path.dirname(HERE), d) for d in ("public-api", "web-api")]

import automation
import main
import ss_api
import ss_web
import tabular


class FakeSmartsheet:
    """Enough of the public API and the web app to run commands end to end."""

    def __init__(self):
        self.sheets, self.rules, self.writes, self.fail_after = {}, [], [], None
        self.add_sheet("Tracker", [("Task", "TEXT_NUMBER"), ("Status", "PICKLIST"), ("Due", "DATE"), ("Owner", "CONTACT_LIST")])

    def add_sheet(self, name, columns):
        sid = 1000 + len(self.sheets)
        self.sheets[sid] = {"id": sid, "name": name, "permalink": f"https://app.smartsheet.com/sheets/tok{sid}", "rows": [],
                            "columns": [{"id": sid * 100 + i, "title": t, "type": k} for i, (t, k) in enumerate(columns)]}
        return self.sheets[sid]

    def call(self, client, method, path, body=None):
        if method != "GET":
            self.writes.append((method, path))
        if method == "GET" and path.startswith("/sheets?"):
            return {"data": list(self.sheets.values())}
        if path.endswith("/sheets"):
            return {"result": self.add_sheet(body["name"], [(c["title"], c["type"]) for c in body["columns"]])}
        sheet = self.sheets[int(re.match(r"/sheets/(\d+)", path).group(1))]
        if method == "POST":
            if self.fail_after is not None and len(sheet["rows"]) >= self.fail_after:
                raise ss_api.ApiError(500, {"message": "broken"})
            sheet["rows"] += [{"id": len(sheet["rows"]) + i, "cells": r["cells"]} for i, r in enumerate(body, 1)]
            return {"result": []}
        size, page = (int((re.search(rf"[?&]{k}=(\d+)", path) or [0, d])[1]) for k, d in (("pageSize", 100000), ("page", 1)))
        return dict(sheet, totalRowCount=len(sheet["rows"]), rows=sheet["rows"][(page - 1) * size:page * size])

    def fetch(self, app, method, path, body=None):
        if "/ancestry" in path:
            return {"folders": [{"sheets": [{"id": 7, "name": "Tracker", "permalink": "https://app.smartsheet.com/sheets/tok1000"}]}]}
        if path.endswith("/columns"):
            return {"columns": [{"id": 70 + i, "title": c["title"]} for i, c in enumerate(self.sheets[1000]["columns"])]}
        data = {}
        if "GetWorkflowsBySheet" in path:
            data = {"workflows": self.rules, "currentGridColumns": [{"columnID": 70 + i, "gridColumnDataType": 9} for i in range(4)]}
        else:
            self.writes.append((method, re.search(r"formAction=(\w+)", path).group(1)))
            if "SaveWorkflow" in path:
                flow = json.loads(json.dumps(body["workflow"]))
                self.rules = [r for r in self.rules if r["id"] != flow["id"]] + [dict(flow, id=flow["id"] or 500 + len(self.rules))]
            else:
                self.rules = [r for r in self.rules if r["id"] != body["workflowID"]]
        return {"serverStatus": True, "errorCode": 0, "data": data}


class CliTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.fake = fake = FakeSmartsheet()
        for patch in (mock.patch.object(ss_api, "ROOT", self.dir), mock.patch.object(ss_api, "LOGS", os.path.join(self.dir, "logs")),
                      mock.patch.object(ss_api, "TARGETS", os.path.join(self.dir, "targets.json")),
                      mock.patch.object(ss_api.Client, "_call", lambda c, *a: fake.call(c, *a)),
                      mock.patch.object(ss_web.WebApp, "_fetch", lambda w, *a: fake.fetch(w, *a)),
                      mock.patch.dict(os.environ, {"SS_TOKEN": "test"})):
            patch.start()
            self.addCleanup(patch.stop)
        self.allow(sheets={"Tracker": 1000})

    def allow(self, sheets):
        ss_api.save_targets({"sandbox": {"workspaces": {"Box": 1}, "sheets": sheets}, "live": {}})

    def file(self, text, name="in.csv"):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_import_creates_a_typed_sheet_and_export_gives_the_same_file_back(self):
        text = "Part,Qty,Due,Done,Owner\n007,5,2026-01-31,true,a@example.com\n\"Bolt, long\",12,2026-02-01,false,\n"
        code, out, err = self.run_cli("import", self.file(text), "--name", "Parts", "--json")
        self.assertEqual(code, 0, err)
        sheet = self.fake.sheets[json.loads(out)["sheetId"]]
        self.assertEqual([c["type"] for c in sheet["columns"]], ["TEXT_NUMBER", "TEXT_NUMBER", "DATE", "CHECKBOX", "CONTACT_LIST"])
        self.assertEqual([c["value"] for c in sheet["rows"][0]["cells"]], ["007", 5, "2026-01-31", True, "a@example.com"])
        path = os.path.join(self.dir, "out.csv")
        self.assertEqual(self.run_cli("export", "Parts", "-o", path)[0], 0)
        with open(path) as f:
            self.assertEqual(f.read(), text)
        self.assertEqual(self.run_cli("export", "Parts", "-o", path)[0], 1)

    def test_dry_run_and_bad_data_write_nothing(self):
        self.assertEqual(self.run_cli("import", self.file("Task,Due\na,2026-01-31\n"), "--sheet", "Tracker", "--dry-run")[0], 0)
        code, _, err = self.run_cli("import", self.file("Task,Due\na,someday\n"), "--sheet", "Tracker")
        self.assertEqual(code, 1)
        self.assertIn("date order", err)
        self.assertEqual(self.run_cli("import", self.file("Task,Nope\na,b\n"), "--sheet", "Tracker")[0], 1)
        self.assertEqual(self.fake.writes, [])

    def test_import_and_automation_refuse_a_sheet_that_is_not_listed(self):
        self.allow(sheets={})
        self.assertEqual(self.run_cli("import", self.file("Task\na\n"), "--sheet", "Tracker")[0], 1)
        self.assertEqual(self.run_cli("automation", "add", "Tracker", "--name", "R", "--when", "added", "--alert", "Owner")[0], 1)
        self.assertEqual(self.fake.writes, [])

    def test_a_stopped_import_says_how_to_continue(self):
        self.fake.fail_after = 500
        path = self.file("Task\n" + "".join(f"t{i}\n" for i in range(700)))
        code, _, err = self.run_cli("import", path, "--sheet", "Tracker")
        self.assertEqual(code, 1)
        self.assertIn("--skip-rows 500", err)
        self.fake.fail_after = None
        self.assertEqual(self.run_cli("import", path, "--sheet", "Tracker", "--skip-rows", "500")[0], 0)
        self.assertEqual([r["cells"][0]["value"] for r in self.fake.sheets[1000]["rows"]], [f"t{i}" for i in range(700)])

    def test_export_reads_every_page(self):
        sheet = self.fake.sheets[1000]
        sheet["rows"] = [{"id": i, "cells": [{"columnId": 100000, "value": i}]} for i in range(2300)]
        code, out, _ = self.run_cli("export", "Tracker", "-o", "-", "--format", "json")
        self.assertEqual((code, len(json.loads(out))), (0, 2300))

    def test_export_warns_about_formulas_and_cleans_the_terminal(self):
        self.fake.sheets[1000]["rows"] = [{"id": 1, "cells": [{"columnId": 100000, "value": "=1+1\x1b[2J"}]}]
        _, out, err = self.run_cli("export", "Tracker", "-o", "-")
        self.assertIn("\x1b", out)
        self.assertIn("--excel-safe", err)
        _, out, err = self.run_cli("export", "Tracker", "-o", "-", "--excel-safe")
        self.assertIn("'=1+1", out)
        self.assertNotIn("--excel-safe", err)
        with mock.patch.object(main.ui, "is_terminal", lambda: True):
            for kind in ("csv", "json"):
                out = self.run_cli("export", "Tracker", "-o", "-", "--format", kind)[1]
                self.assertNotIn("\x1b", out)
                self.assertIn("\n", out)

    def test_automation_add_replace_and_delete(self):
        add = ["automation", "add", "Tracker", "--name", "Done alert", "--when", "changed:Status=Done", "--alert", "Owner"]
        self.assertEqual(self.run_cli(*add, "--dry-run")[0], 0)
        self.assertEqual(self.fake.rules, [])
        code, _, err = self.run_cli(*add)
        self.assertEqual(code, 0, err)
        trigger = self.fake.rules[0]["rootNode"]["trigger"]
        self.assertEqual(trigger["changeCriteriaList"], [{"columnID": 71, "type": "DmCellChangeCriteria_v1", "values": [{"displayValue": "Done", "numericValue": None}]}])
        self.assertEqual(self.run_cli(*add)[0], 1)
        self.assertEqual(self.run_cli(*add, "--if", "Due is not blank", "--replace")[0], 0)
        self.assertEqual(len(self.fake.rules), 1)
        self.assertEqual(self.run_cli("automation", "delete", "Tracker", str(self.fake.rules[0]["id"]))[0], 0)
        self.assertEqual(self.fake.rules, [])
        saved = [f for f in os.listdir(os.path.join(self.dir, "logs", "backups")) if f.startswith("rule-")]
        self.assertTrue(saved)

    def test_a_rule_that_reads_back_differently_is_an_error(self):
        real = self.fake.fetch

        def broken(app, method, path, body=None):
            if "SaveWorkflow" in path:
                body = json.loads(json.dumps(body))
                body["workflow"]["rootNode"]["trigger"]["type"] = "DmDateTrigger_v1"
            return real(app, method, path, body)
        self.fake.fetch = broken
        code, _, err = self.run_cli("automation", "add", "Tracker", "--name", "R", "--when", "added", "--alert", "Owner")
        self.assertEqual(code, 1)
        self.assertIn("reads back differently", err)

    def test_the_menu_builds_a_command_that_parses(self):
        for i, (_, _, questions) in enumerate(main.MENU, 1):
            answers = iter([str(i)] + ["-x y" for _ in questions])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                args = main.parser().parse_args(main.menu(lambda _: next(answers)))
            self.assertTrue(callable(args.run))


class DataTest(unittest.TestCase):
    def test_types_are_only_guessed_when_the_whole_column_agrees(self):
        guess = tabular.guess_type
        self.assertEqual(guess(["2026-01-31", "", "soon"]), "TEXT_NUMBER")
        self.assertEqual(guess(["01/31/2026", "02/01/2026"]), "DATE")
        self.assertEqual(guess(["01/02/2026"]), "TEXT_NUMBER")
        self.assertEqual(guess(["01/02/2026"], "dmy"), "DATE")
        self.assertEqual(tabular.convert("x", "TEXT_NUMBER", ["1", "02"]), ["1", "02"])
        self.assertEqual(tabular.convert("x", "TEXT_NUMBER", ["1", "", "2.5"]), [1, None, 2.5])
        self.assertEqual(tabular.convert("x", "TEXT_NUMBER", ["12345678901234567"]), ["12345678901234567"])

    def test_excel_safe_only_changes_text(self):
        self.assertEqual([tabular.csv_text(v, True) for v in ("=1+1", -5, "ok", None, True)], ["'=1+1", "-5", "ok", "", "true"])


class RuleTest(unittest.TestCase):
    def build(self, **kw):
        public = [{"title": t, "type": k} for t, k in (("Status", "PICKLIST"), ("Due", "DATE"), ("Owner", "CONTACT_LIST"), ("Modified", "DATETIME"))]
        cols = automation.Columns(public, [{"id": i, "title": c["title"]} for i, c in enumerate(public, 1)],
                                  [{"columnID": float(i), "gridColumnDataType": 9} for i in range(1, 5)])
        kw = {"when": ["added"], "alert": ["Owner"], **kw}
        return automation.build(7, "R", cols=cols, now=datetime.datetime(2026, 11, 24, 15, tzinfo=datetime.timezone.utc), **kw)

    def test_weekly_matches_the_captured_shape(self):
        t = self.build(when=["weekly:mon@8"])["rootNode"]["trigger"]
        self.assertEqual((t["startsOn"], t["triggerTimestamp"], t["hourOfDay"]), (1795478400000, 1795564800000, 8))

    def test_conditions(self):
        flow = self.build(conditions=["Status != Closed", "Modified not in last 14 days", "Owner is not blank"])
        tests = flow["rootNode"]["childNode"]["conditionNodes"][0]["conditions"]
        self.assertEqual([(c["columnID"], c["operator"]) for c in tests], [(1, 120), (4, 130), (3, 112)])
        self.assertEqual([c["columnID"] for c in flow["sheetColumns"]], [1, 4, 3])

    def test_unproven_or_wrong_input_is_refused(self):
        for bad in ({"when": ["weekly:tue@8"]}, {"when": ["date:Status@8"]}, {"when": ["date:Due@25"]}, {"alert": ["Status"]},
                    {"alert": ["a@example.com"]}, {"record_date": "Due"}, {"alert": [], "record_date": "Nope"}, {"conditions": ["Status"]}):
            with self.subTest(bad), self.assertRaises(automation.RuleError):
                self.build(**bad)


if __name__ == "__main__":
    unittest.main()
