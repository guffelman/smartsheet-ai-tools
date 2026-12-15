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
import rowedit
import ss_api
import ss_web
import tabular


class FakeSmartsheet:
    """Enough of the public API and the web app to run commands end to end."""

    def __init__(self):
        self.sheets, self.rules, self.writes, self.fail_after = {}, [], [], None
        self.ignore_updates = False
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
        if method == "DELETE":
            gone = {int(i) for i in re.search(r"ids=([\d,]+)", path).group(1).split(",")}
            while True:
                more = gone | {r["id"] for r in sheet["rows"] if r.get("parentId") in gone}
                if more == gone:
                    break
                gone = more
            sheet["rows"] = [r for r in sheet["rows"] if r["id"] not in gone]
            return {"result": sorted(gone)}
        if method == "PUT":
            for change in body:
                row = next(r for r in sheet["rows"] if r["id"] == change["id"])
                for new in change["cells"]:
                    row["cells"] = [c for c in row["cells"] if c["columnId"] != new["columnId"]]
                    if new["value"] != "" and not self.ignore_updates:
                        row["cells"].append(dict(new))
            return {"result": []}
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

    def test_a_new_sheet_can_be_previewed_before_setup(self):
        os.remove(ss_api.TARGETS)
        path = self.file("Task\na\n", "fresh.csv")
        with mock.patch.dict(os.environ):
            del os.environ["SS_TOKEN"]
            code, out, err = self.run_cli("import", path, "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("fresh", out)
        self.assertIn("smartsheet setup", err)
        self.assertEqual(self.run_cli("import", path)[0], 1)
        self.assertEqual(self.run_cli("import", path, "--workspace", "Other", "--dry-run")[0], 1)
        self.assertEqual(self.fake.writes, [])

    def fill(self, *lines):
        """Rows 1, 2, 3... as (task, status, parent id)."""
        self.fake.sheets[1000]["rows"] = [
            {"id": n, "rowNumber": n, **({"parentId": parent} if parent else {}),
             "cells": [{"columnId": 100000 + i, "value": v} for i, v in enumerate((task, status)) if v is not None]}
            for n, (task, status, parent) in enumerate(lines, 1)]

    def confirmed(self, *argv):
        """Dry-run a rows command and return its --expect arguments."""
        code, out, err = self.run_cli(*argv, "--dry-run", "--json")
        self.assertEqual(code, 0, err)
        return ["--expect", json.loads(out)["expect"]]

    def column(self, i):
        return [next((c["value"] for c in r["cells"] if c["columnId"] == 100000 + i), None) for r in self.fake.sheets[1000]["rows"]]

    def test_rows_list_gives_ids_and_filters(self):
        self.fill(("a", "Open", None), ("b", "Done", None), ("c", None, None))
        code, out, err = self.run_cli("rows", "list", "Tracker", "--where", "Status!=Done", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([(r["id"], r["cells"]["Task"]) for r in json.loads(out)], [(1, "a"), (3, "c")])

    def test_rows_update_needs_the_previewed_count(self):
        self.fill(("a", "Open", None), ("b", "Open", None), ("c", "Done", None))
        change = ["rows", "update", "Tracker", "--where", "Status=open", "--set", "Status=Done", "--set", "Due=2026-01-31"]
        code, _, err = self.run_cli(*change, "--dry-run")
        self.assertEqual(code, 0, err)
        good = self.confirmed(*change)
        self.assertIn(" ".join(good), err)
        self.assertTrue(good[1].startswith("2-"))
        for wrong in ([], ["--expect", "2"], ["--expect", "2-00000000"]):
            self.assertEqual(self.run_cli(*change, *wrong)[0], 1)
        self.assertEqual(self.fake.writes, [])
        code, _, err = self.run_cli(*change, *good)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.column(1), ["Done", "Done", "Done"])
        self.assertEqual(self.column(2), ["2026-01-31", "2026-01-31", None])
        self.assertTrue(os.listdir(os.path.join(self.dir, "logs", "backups")))

    def test_rows_update_can_clear_a_cell_and_checks_what_was_saved(self):
        self.fill(("a", "Open", None))
        clear = ["rows", "update", "Tracker", "--id", "1", "--set", "Status="]
        self.assertEqual(self.run_cli(*clear, *self.confirmed(*clear))[0], 0)
        self.assertEqual(self.column(1), [None])
        self.fake.ignore_updates = True
        change = ["rows", "update", "Tracker", "--id", "1", "--set", "Status=Done"]
        code, _, err = self.run_cli(*change, *self.confirmed(*change))
        self.assertEqual(code, 1)
        self.assertIn("reads back differently", err)

    def test_rows_update_refuses_formulas_links_and_bad_values(self):
        self.fill(("a", "Open", None))
        status = self.fake.sheets[1000]["rows"][0]["cells"][1]
        go = lambda value: self.run_cli("rows", "update", "Tracker", "--id", "1", "--set", value, "--dry-run")[0]
        for extra in ({"formula": "=1"}, {"linkInFromCell": {"sheetId": 5}}):
            status.update(extra)
            self.assertEqual(go("Status=Done"), 1)
            status.pop(next(iter(extra)))
        self.assertEqual(go("Due=soon"), 1)
        self.assertEqual(go("Nope=x"), 1)
        self.fake.sheets[1000]["columns"][1]["formula"] = "=1"
        self.assertEqual(go("Status=Done"), 1)
        self.assertEqual(self.fake.writes, [])

    def test_rows_delete_counts_child_rows(self):
        self.fill(("top", "Old", None), ("child", "Open", 1), ("grandchild", "Old", 2), ("other", "Open", None))
        drop = ["rows", "delete", "Tracker", "--where", "Status=Old"]
        code, out, err = self.run_cli(*drop, "--dry-run")
        self.assertEqual(code, 0, err)
        good = self.confirmed(*drop)
        self.assertTrue(good[1].startswith("3-"))
        self.assertIn("child", out)
        self.assertEqual(self.run_cli(*drop, "--expect", "2-00000000")[0], 1)
        self.assertEqual(self.fake.writes, [])
        self.assertEqual(self.run_cli(*drop, *good)[0], 0)
        self.assertEqual(self.column(0), ["other"])
        self.assertEqual([p.split("ids=")[1].split("&")[0] for m, p in self.fake.writes if m == "DELETE"], ["1"])

    def test_rows_writes_refuse_an_unlisted_sheet_an_unknown_id_and_no_filter(self):
        self.fill(("a", "Open", None))
        good = self.confirmed("rows", "delete", "Tracker", "--id", "1")
        self.assertEqual(self.run_cli("rows", "delete", "Tracker", "--id", "99", *good)[0], 1)
        self.assertEqual(self.run_cli("rows", "delete", "Tracker", *good)[0], 1)
        self.allow(sheets={})
        self.assertEqual(self.run_cli("rows", "delete", "Tracker", "--id", "1", *good)[0], 1)
        self.assertEqual(self.fake.writes, [])

    def test_the_code_covers_the_rows_their_contents_and_the_change(self):
        self.fill(("a", "Open", None), ("b", "Done", None))
        change = ["rows", "update", "Tracker", "--where", "Status=Open", "--set", "Due=2026-01-31"]
        good = self.confirmed(*change)
        self.assertEqual(self.run_cli(*change[:-1], "Due=2026-02-01", *good)[0], 1)
        self.assertEqual(self.run_cli("rows", "delete", "Tracker", "--where", "Status=Open", *good)[0], 1)
        self.fill(("a", "Done", None), ("b", "Open", None))
        self.assertEqual(self.run_cli(*change, *good)[0], 1)
        self.fill(("edited", "Open", None), ("b", "Done", None))
        self.assertEqual(self.run_cli(*change, *good)[0], 1)
        self.assertEqual(self.fake.writes, [])

    def test_rows_that_change_during_the_live_prompt_are_not_written(self):
        self.fill(("a", "Open", None))
        for command in (["rows", "delete", "Tracker", "--id", "1"], ["rows", "update", "Tracker", "--id", "1", "--set", "Status=Done"]):
            self.fill(("a", "Open", None))
            good = self.confirmed(*command)

            def prompt(client, sheet_id):
                self.fill(("a", "Open", None), ("new child", "Open", 1))
                self.fake.sheets[1000]["rows"][0]["cells"][1]["formula"] = "=1"
            with mock.patch.object(ss_api.Client, "authorize_sheet", prompt):
                self.assertEqual(self.run_cli(*command, *good)[0], 1)
        self.assertEqual(self.fake.writes, [])

    def test_a_live_sheet_without_a_terminal_says_nothing_was_written(self):
        self.fill(("a", "Open", None))
        ss_api.save_targets({"sandbox": {}, "live": {"sheets": {"Tracker": 1000}}})
        command = ["rows", "delete", "Tracker", "--id", "1"]
        real = open

        def no_tty(path, *a, **k):
            if path == "/dev/tty":
                raise OSError(6, "Device not configured")
            return real(path, *a, **k)
        with mock.patch("builtins.open", no_tty):
            code, _, err = self.run_cli(*command, *self.confirmed(*command))
        self.assertEqual(code, 1)
        self.assertNotIn("may still", err)
        self.assertIn("person at a terminal", err)

    def test_column_titles_are_cleaned_in_tables(self):
        self.fill(("a", "Open", None))
        self.fake.sheets[1000]["columns"][0]["title"] = "T\x1b[2J" + "x" * 80
        out = self.run_cli("rows", "list", "Tracker")[1]
        self.assertNotIn("\x1b", out)
        self.assertNotIn("x" * 40, out)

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


class FilterTest(unittest.TestCase):
    COLUMNS = [{"id": 1, "title": "Done", "type": "CHECKBOX"}, {"id": 2, "title": "Cost = net", "type": "TEXT_NUMBER"},
               {"id": 3, "title": "Cost", "type": "TEXT_NUMBER"}, {"id": 4, "title": "Due", "type": "DATE"},
               {"id": 5, "title": "Modified", "type": "DATETIME"}]

    def hits(self, text, *cells):
        test = rowedit.parse_where(text, self.COLUMNS)
        return test({"cells": [{"columnId": c, "value": v} for c, v in cells]})

    def test_filters(self):
        self.assertTrue(self.hits("Done is not checked"))
        self.assertTrue(self.hits("Done=false"))
        self.assertTrue(self.hits("Done is checked", (1, True)))
        self.assertTrue(self.hits("Cost = net = 5", (2, 5.0)))
        self.assertTrue(self.hits("Cost=5", (3, 5)))
        self.assertFalse(self.hits("Cost=5", (2, 5)))
        self.assertTrue(self.hits("Cost is blank"))
        self.assertTrue(self.hits("Cost is not blank", (3, 0)))
        self.assertFalse(self.hits("Cost!=5.00", (3, 5)))
        self.assertFalse(self.hits("Due!=01/31/2026", (4, "2026-01-31")))
        self.assertTrue(self.hits("Due=01/31/2026", (4, "2026-01-31")))

    def test_unclear_filters_are_refused(self):
        for bad in ("Cost", "Nope=1", "Cost>5", "Cost is checked", "Cost=", "Done!=yes", "Done is blank", "Due!=soon", "Due=01/02/2026", "Modified!=2026-01-31"):
            with self.subTest(bad), self.assertRaises((rowedit.RowError, tabular.DataError)):
                rowedit.parse_where(bad, self.COLUMNS)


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
