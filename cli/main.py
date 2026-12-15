"""smartsheet: sheets, CSV import and export, and sheet automations from the command line."""
import argparse
import datetime
import glob
import io
import json
import os
import re
import shlex
import sys

import automation
import rowedit
import ss_api
import tabular
import ui
from ss_web import Refused as WebRefused, WebApp, WebError

BATCH = 500
DELETE_BATCH = 100
PAGE = 1000
STALE_DAYS = 90
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "docs", "private-api")


class CliError(Exception):
    pass


# ---------------------------------------------------------------- finding things

def api_client():
    if not os.environ.get("SS_TOKEN"):
        raise CliError("SS_TOKEN is not set. Create a token in Smartsheet under Personal Settings > API Access.")
    return ss_api.Client()


def targets():
    if not os.path.exists(ss_api.TARGETS):
        return {t: {"workspaces": {}, "folders": {}, "sheets": {}} for t in ("sandbox", "live")}
    return ss_api.load_targets()


def need_targets():
    if not os.path.exists(ss_api.TARGETS):
        raise CliError("nothing is set up for writing yet. Run 'smartsheet setup' first.")


def find_one(items, ref, kind):
    ref = ref.strip()
    link = ref.split("?")[0].rstrip("/") if ref.startswith("https://") else None
    hits = [i for i in items if str(i["id"]) == ref or (link and (i.get("permalink") or "").rstrip("/") == link)]
    hits = hits or [i for i in items if i["name"].lower() == ref.lower()]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise CliError(f"{len(hits)} {kind}s are named '{ref}'. Use an ID: {', '.join(str(h['id']) for h in hits)}")
    raise CliError(f"no {kind} matches '{ref}'")


def find_sheet(api, ref):
    if ref.isdigit():
        return api.get(f"/sheets/{ref}?pageSize=1")
    return api.get(f"/sheets/{find_one(api.get('/sheets?includeAll=true')['data'], ref, 'sheet')['id']}?pageSize=1")


def full_sheet(api, ref):
    """The whole sheet, read in pages."""
    sheet = find_sheet(api, ref)
    rows, page = {}, 1
    while True:
        got = api.get(f"/sheets/{sheet['id']}?include=objectValue&level=2&pageSize={PAGE}&page={page}")
        rows.update((r["id"], r) for r in got["rows"])
        ui.progress(min(len(rows), got["totalRowCount"]), got["totalRowCount"], "Reading")
        if not got["rows"] or len(rows) >= got["totalRowCount"]:
            break
        page += 1
    if len(rows) != got["totalRowCount"]:
        raise CliError(f"read {len(rows)} of {got['totalRowCount']} rows; the sheet changed while reading. Try again.")
    return dict(got, rows=list(rows.values()))


def emit(args, data, show):
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        show()


# ---------------------------------------------------------------- setup

def setup(args):
    api = api_client()
    os.makedirs(ss_api.ROOT, mode=0o700, exist_ok=True)
    if not os.path.exists(ss_api.TARGETS):
        ss_api.save_targets(targets())
    ws = api.ensure_sandbox()
    ui.ok(f"sandbox workspace '{ss_api.SANDBOX_NAME}' ({ws}) is ready. Settings are in {ss_api.ROOT}")


def confirm_typed(name, question):
    """Ask on the terminal itself, so a script or an agent can't answer through stdin."""
    try:
        with open("/dev/tty", "r+") as tty:
            tty.write(f"{question} Type '{ui.clean(name)}' to continue: ")
            tty.flush()
            if tty.readline().strip() == ui.clean(name).strip():
                return
    except OSError:
        raise CliError("this needs a person at a terminal to confirm")
    raise CliError("the name did not match; nothing changed")


def allow(args):
    need_targets()
    api = api_client()
    kind = args.kind + "s"
    found = find_sheet(api, args.ref) if args.kind == "sheet" else find_one(api.get("/workspaces?includeAll=true")["data"], args.ref, "workspace")
    current = ss_api.find_target(kind, found["id"])
    if current:
        return ui.ok(f"'{found['name']}' is already listed as {current[0]}")
    confirm_typed(found["name"], f"Allow writes to the {args.kind} '{ui.clean(found['name'])}' ({found['id']})?")
    data = targets()
    listed = data["live"].setdefault(kind, {})
    listed[found["name"] if found["name"] not in listed else f"{found['name']} ({found['id']})"] = found["id"]
    ss_api.save_targets(data)
    ui.ok(f"'{found['name']}' is listed as live: each run that writes to it asks for its name")


# ---------------------------------------------------------------- reading

def list_sheets(args):
    found = api_client().get("/sheets?includeAll=true")["data"]
    found = [s for s in found if args.search.lower() in s["name"].lower()]
    data = [{k: s.get(k) for k in ("id", "name", "modifiedAt", "permalink")} for s in found]
    emit(args, data, lambda: ui.table(["Sheet", "ID", "Modified"], [[s["name"], s["id"], (s["modifiedAt"] or "")[:10]] for s in data]))


def show(args):
    s = find_sheet(api_client(), args.sheet)
    data = {"id": s["id"], "name": s["name"], "permalink": s["permalink"], "rows": s["totalRowCount"],
            "columns": [{k: c[k] for k in ("id", "title", "type", "primary", "options", "formula", "systemColumnType") if k in c} for c in s["columns"]]}

    def pretty():
        print(ui.paint(ui.clean(s["name"]), "bold") + f"  {s['totalRowCount']} rows\n")
        ui.table(["Column", "Type", "Notes"], [[c["title"], c["type"], "formula" if c.get("formula") else
                 "system" if c.get("systemColumnType") else ", ".join(map(str, c.get("options", [])))] for c in data["columns"]])
    emit(args, data, pretty)


def export(args):
    sheet = full_sheet(api_client(), args.sheet)
    kind = args.format or ("json" if args.output.endswith(".json") else "csv")
    path = args.output or f"{re.sub(r'[^A-Za-z0-9._ -]+', '_', sheet['name']).strip('. ') or sheet['id']}.{kind}"

    def write(f):
        if kind == "csv":
            return tabular.write_csv(f, sheet, args.display, args.excel_safe)
        data = list(tabular.records(sheet, args.display))
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        return len(data)
    risky = tabular.formula_like(sheet, args.display) if kind == "csv" and not args.excel_safe else 0
    if risky:
        ui.note(f"{risky} text values start with = + - or @, which a spreadsheet app may run as a formula. "
                "Use --excel-safe if the file will be opened in one.", "yellow")
    if path == "-":
        text = io.StringIO()
        write(text)
        lines = text.getvalue().split("\n")
        sys.stdout.write("\n".join(map(ui.clean, lines) if ui.is_terminal() else lines))
        return
    try:
        with open(path, "w" if args.force else "x", newline="", encoding="utf-8") as f:
            n = write(f)
    except FileExistsError:
        raise CliError(f"{path} already exists; pass --force to replace it")
    emit(args, {"file": os.path.abspath(path), "rows": n}, lambda: ui.ok(f"exported {n} rows to {path}"))


# ---------------------------------------------------------------- import

def pick_workspace(ref):
    listed = {(name, str(i)) for tier in ("sandbox", "live") for name, i in targets()[tier].get("workspaces", {}).items()}
    if not ref:
        sandbox = targets()["sandbox"].get("workspaces", {})
        if len(sandbox) == 1:
            return next(iter(sandbox.items()))
        raise CliError("say which workspace with --workspace")
    hits = [(n, i) for n, i in listed if ref == i or ref.lower() == n.lower()]
    if len(hits) != 1:
        raise CliError(f"'{ref}' is not one workspace you have allowed. Run: smartsheet allow workspace \"{ref}\"")
    return hits[0]


def import_csv(args):
    headers, rows = tabular.read_csv(args.file)
    if args.sheet and (args.workspace or args.name or args.type):
        raise CliError("--workspace, --name and --type are for a new sheet, not with --sheet")
    if not 0 <= args.skip_rows <= len(rows):
        raise CliError(f"--skip-rows must be from 0 to {len(rows)}")
    api = None
    if args.sheet:
        api = api_client()
        sheet = find_sheet(api, args.sheet)
        have = {c["title"]: c for c in sheet["columns"]}
        missing = [h for h in headers if h not in have]
        if missing:
            raise CliError(f"not columns in '{sheet['name']}': {', '.join(missing)}")
        fixed = [h for h in headers if have[h].get("formula") or have[h].get("systemColumnType")]
        if fixed:
            raise CliError(f"Smartsheet fills these columns itself, so remove them from the file: {', '.join(fixed)}")
        columns, where = [have[h] for h in headers], f"add to '{sheet['name']}'"
    else:
        overrides = {}
        for t in args.type:
            title, eq, kind = t.rpartition("=")
            if not eq:
                raise CliError(f"--type '{t}' should look like 'Column=DATE'")
            overrides[title] = kind.upper()
        columns = tabular.new_columns(headers, rows, overrides, args.dates)
        name = args.name or os.path.splitext(os.path.basename(args.file))[0][:50]
        unready = args.dry_run and not args.workspace and not os.path.exists(ss_api.TARGETS)
        if unready:
            ws_name = ss_api.SANDBOX_NAME
        else:
            need_targets()
            ws_name, ws_id = pick_workspace(args.workspace)
        if any(name in targets()[t].get("sheets", {}) for t in ("sandbox", "live")):
            raise CliError(f"a sheet named '{name}' is already listed. Use --name for a new one or --sheet to add to it.")
        where = f"create '{name}' in '{ws_name}'"
    # Converted once with stand-in IDs so bad data stops here, before anything is created.
    tabular.to_rows(headers, rows, {c["title"]: {"id": 0, "type": c["type"]} for c in columns}, args.dates)

    todo = len(rows) - args.skip_rows
    if not args.json or args.dry_run:
        plan = {"action": where, "rows": todo, "columns": [{"title": c["title"], "type": c["type"]} for c in columns]}

        def pretty():
            print(ui.paint(ui.clean(where), "bold") + f"  {todo} rows\n")
            ui.table(["Column", "Type", "First value"], [[c["title"], c["type"], next((r[i] for r in rows if r[i]), "")] for i, c in enumerate(columns)])
        emit(args, plan, pretty)
    if args.dry_run:
        ui.note("Dry run: nothing was written.")
        if not args.sheet and unready:
            ui.note("Run 'smartsheet setup' before the import itself. It creates that workspace.")
        return

    api = api or api_client()
    if not args.sheet:
        made = api.create_sheet(ws_id, {"name": name, "columns": columns})
        sheet = find_sheet(api, str(made["id"]))
        have = {c["title"]: c for c in sheet["columns"]}
    else:
        need_targets()
        api.authorize_sheet(sheet["id"])
    bodies = tabular.to_rows(headers, rows, have, args.dates)[args.skip_rows:]
    for start in range(0, len(bodies), BATCH):
        batch = bodies[start:start + BATCH]
        try:
            api.write("POST", f"/sheets/{sheet['id']}/rows", batch, rows=len(batch))
        except (ss_api.ApiError, OSError) as e:
            raise CliError(f"stopped after {start} of {len(bodies)} rows: {e}. The failed batch may still have been saved, so check the end of "
                           f"sheet {sheet['id']} first, then continue with --sheet {sheet['id']} --skip-rows {args.skip_rows + start}")
        ui.progress(start + len(batch), len(bodies), "Importing")
    after = find_sheet(api, str(sheet["id"]))["totalRowCount"]
    expected = sheet["totalRowCount"] + len(bodies)
    result = {"sheetId": sheet["id"], "name": sheet["name"], "permalink": sheet["permalink"], "rowsImported": len(bodies), "totalRows": after}
    emit(args, result, lambda: ui.ok(f"imported {len(bodies)} rows into '{sheet['name']}': {sheet['permalink']}"))
    if after != expected:
        raise CliError(f"the sheet has {after} rows but {expected} were expected; check it before importing again")


# ---------------------------------------------------------------- rows

def count(n, noun="row"):
    return f"{n} {noun}{'' if n == 1 else 's'}"


def row_data(sheet, rows):
    return [{"id": r["id"], "rowNumber": r["rowNumber"], "cells": cells}
            for r, cells in zip(rows, tabular.records(dict(sheet, rows=rows)))]


def row_table(sheet, rows):
    titles = [c["title"] for c in sheet["columns"]]
    ui.table(["Row", "ID"] + titles, [[r["rowNumber"], r["id"]] + [tabular.csv_text(v) for v in r["cells"].values()]
                                      for r in row_data(sheet, rows)], limit=24)


def rows_list(args):
    sheet = full_sheet(api_client(), args.sheet)
    rows = rowedit.select(sheet, args.where, args.id, args.dates)
    emit(args, row_data(sheet, rows), lambda: row_table(sheet, rows))


def matching(args, sheet):
    rows = rowedit.select(sheet, args.where, args.id, args.dates)
    if not rows:
        raise CliError("no rows match")
    return rows


def confirm_plan(args, api, action, plan, extra):
    """Return the plan to carry out, or None after a dry run.

    `plan(sheet)` gives (rows, changes, what to send). It is worked out again after the typed
    prompt and the backup, because the sheet can change while a person is answering.
    """
    if not args.where and not args.id:
        raise CliError("say which rows with --where or --id")
    sheet = full_sheet(api, args.sheet)
    rows, changes, send = plan(sheet)
    code = rowedit.plan_code(action, sheet, rows, changes)
    if args.dry_run:
        def pretty():
            print(ui.paint(ui.clean(f"{action} {count(len(rows))} on '{sheet['name']}'"), "bold") + "\n")
            row_table(sheet, rows)
        emit(args, {"action": action, "count": len(rows), "expect": code, **extra(rows, changes), "rows": row_data(sheet, rows)}, pretty)
        ui.note(f"Dry run: nothing was written. To go ahead, replace --dry-run with --expect {code}")
        return None
    stale = CliError(f"this would {action} {count(len(rows))}, which is not what --expect came from. Nothing was written. Run it with --dry-run again.")
    if args.expect != code:
        raise stale if args.expect else CliError("run it with --dry-run first, then pass the --expect code it prints")
    need_targets()
    try:
        api.authorize_sheet(sheet["id"])
    except OSError as e:
        raise CliError(f"nothing was written. A live sheet needs a person at a terminal to type its name, and the backup has to succeed first ({e}).")
    sheet = full_sheet(api, str(sheet["id"]))
    rows, changes, send = plan(sheet)
    if rowedit.plan_code(action, sheet, rows, changes) != code:
        raise stale
    return sheet, rows, changes, send


def rows_update(args):
    api = api_client()

    def plan(sheet):
        rows = matching(args, sheet)
        changes = rowedit.parse_set(args.set, sheet["columns"], args.dates)
        rowedit.check_replaceable(rows, changes)
        return rows, changes, rowedit.update_bodies(rows, changes)

    def extra(rows, changes):
        ui.note("Set " + ", ".join(f"{c['title']} = {tabular.csv_text(v) or '(blank)'}" for c, v in changes))
        for c, v in changes:
            if c.get("options") and v != "" and str(v) not in c["options"]:
                ui.note(f"'{v}' is not one of the choices in '{c['title']}': {', '.join(c['options'])}", "yellow")
        return {"set": {c["title"]: v for c, v in changes}}
    ready = confirm_plan(args, api, "update", plan, extra)
    if not ready:
        return
    sheet, rows, changes, bodies = ready
    for start in range(0, len(bodies), BATCH):
        batch = bodies[start:start + BATCH]
        try:
            api.write("PUT", f"/sheets/{sheet['id']}/rows", batch, rows=len(batch))
        except (ss_api.ApiError, OSError) as e:
            raise CliError(f"stopped after {start} of {count(len(bodies))}: {e}. The failed batch may still have been saved. "
                           "Check with 'smartsheet rows list' before running it again.")
        ui.progress(start + len(batch), len(bodies), "Updating")
    ids = [r["id"] for r in rows]
    wrong = rowedit.not_saved(full_sheet(api, str(sheet["id"])), ids, changes)
    if wrong:
        raise CliError(f"{len(wrong)} of {count(len(ids))}: reads back differently: {', '.join(map(str, wrong[:10]))}")
    emit(args, {"sheetId": sheet["id"], "updated": ids}, lambda: ui.ok(f"updated {count(len(ids))} on '{sheet['name']}'"))


def rows_delete(args):
    api = api_client()

    def plan(sheet):
        chosen = matching(args, sheet)
        rows, top = rowedit.with_children(sheet, chosen)
        if args.dry_run and len(rows) > len(chosen):
            ui.note(f"This includes {count(len(rows) - len(chosen), 'child row')}, which Smartsheet deletes with their parent.", "yellow")
        return rows, (), top
    ready = confirm_plan(args, api, "delete", plan, lambda rows, changes: {})
    if not ready:
        return ui.note("The backup can't restore attachments or comments on these rows.")
    sheet, rows, _, top = ready
    for start in range(0, len(top), DELETE_BATCH):
        batch = top[start:start + DELETE_BATCH]
        try:
            api.write("DELETE", f"/sheets/{sheet['id']}/rows?ids={','.join(map(str, batch))}&ignoreRowsNotFound=false", rows=len(batch))
        except (ss_api.ApiError, OSError) as e:
            raise CliError(f"stopped after {start} of {len(top)} top-level rows: {e}. The failed batch may still have been deleted. "
                           "Check with 'smartsheet rows list' before running it again.")
        ui.progress(start + len(batch), len(top), "Deleting")
    ids = {r["id"] for r in rows}
    left = ids & {r["id"] for r in full_sheet(api, str(sheet["id"]))["rows"]}
    if left:
        raise CliError(f"{len(left)} of {count(len(ids))} still on the sheet: {', '.join(map(str, sorted(left)[:10]))}")
    emit(args, {"sheetId": sheet["id"], "deleted": sorted(ids)},
         lambda: ui.ok(f"deleted {count(len(ids))} from '{sheet['name']}'; a copy of the sheet is in {os.path.join(ss_api.LOGS, 'backups')}"))


# ---------------------------------------------------------------- automations

def browser():
    return WebApp(os.environ.get("SS_BROWSER_SESSION", "default"))


def web_sheet(web, sheet):
    """The web app's own ID for a sheet, matched on its link because names can repeat."""
    token = sheet["permalink"].rstrip("/").rsplit("/", 1)[1]
    for s in web.sheets_near(token):
        if (s.get("permalink") or "").split("?")[0].rstrip("/").endswith("/" + token):
            return int(s["id"])
    raise CliError(f"the web app did not return '{sheet['name']}'. The sheet has to be in a workspace you can open.")


def load_rules(args):
    api = api_client()
    sheet = find_sheet(api, args.sheet)
    web = browser()
    web_id = web_sheet(web, sheet)
    return api, sheet, web, web_id, web.workflows(web_id)


def permit(api, web, sheet, web_id):
    """Apply the public API's write rules to the web app: listed target, backup, typed name when live."""
    need_targets()
    api.authorize_sheet(sheet["id"])
    web.allowed.add(web_id)
    web.write_log = ss_api.web_log()


def backup_rule(sheet, flow):
    folder = os.path.join(ss_api.LOGS, "backups")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"rule-{sheet['id']}-{int(flow['id'])}-{datetime.datetime.now():%Y%m%d-%H%M%S}.json")
    with open(path, "w") as f:
        json.dump(flow, f, indent=2)
    return path


def rules_list(args):
    flows = load_rules(args)[4]["workflows"]
    emit(args, flows, lambda: ui.table(["Rule", "ID", "On", "When", "Action"], [
        [f["name"], int(f["id"]), "yes" if f.get("enabled") else "no", *automation.describe(f)] for f in flows]))


def rules_add(args):
    api, sheet, web, web_id, found = load_rules(args)
    same = [f for f in found["workflows"] if f["name"] == args.name]
    if same and not args.replace:
        raise CliError(f"'{args.name}' already exists on this sheet; pass --replace to change it")
    if len(same) > 1:
        raise CliError(f"{len(same)} rules are named '{args.name}'; rename or delete the extras first")
    contacts = dict(c.rpartition("=")[::2] for c in args.contact)
    if not all(i.isdigit() for i in contacts.values()):
        raise CliError("--contact should look like person@example.com=60000001")
    cols = automation.Columns(sheet["columns"], web.grid_columns(web_id), found["currentGridColumns"])
    flow = automation.build(web_id, args.name, args.when, cols, args.conditions, args.alert, args.record_date, args.assign,
                            contacts, args.subject, args.message, not args.off, same[0]["id"] if same else None)
    if args.dry_run:
        emit(args, flow, lambda: ui.table(["Rule", "On", "When", "Conditions", "Action"], [[args.name, "no" if args.off else "yes",
             " / ".join(args.when), " and ".join(args.conditions) or "none", automation.describe(flow)[1]]]))
        return ui.note("Dry run: nothing was written.")
    permit(api, web, sheet, web_id)
    if same:
        ui.note(f"previous version saved to {backup_rule(sheet, same[0])}")
    web.save_workflow(flow)
    saved = [f for f in web.workflows(web_id)["workflows"] if f["name"] == args.name]
    if len(saved) != 1 or automation.shape(saved[0]) != automation.shape(flow):
        raise CliError(f"Smartsheet saved '{args.name}' but it reads back differently. Open the sheet's automations and check it before relying on it.")
    emit(args, {"id": int(saved[0]["id"]), "name": args.name, "enabled": not args.off},
         lambda: ui.ok(f"{'replaced' if same else 'added'} '{args.name}' on '{sheet['name']}'{' (off)' if args.off else ''}"))


def rules_delete(args):
    api, sheet, web, web_id, found = load_rules(args)
    flow = next((f for f in found["workflows"] if int(f["id"]) == args.id), None)
    if not flow:
        raise CliError(f"rule {args.id} is not on '{sheet['name']}'")
    if args.dry_run:
        return ui.note(f"Dry run: would delete '{flow['name']}'.")
    permit(api, web, sheet, web_id)
    path = backup_rule(sheet, flow)
    web.delete_workflow(web_id, flow["id"])
    if any(int(f["id"]) == args.id for f in web.workflows(web_id)["workflows"]):
        raise CliError(f"'{flow['name']}' is still on the sheet")
    emit(args, {"deleted": args.id, "backup": path}, lambda: ui.ok(f"deleted '{flow['name']}'; a copy is in {path}"))


# ---------------------------------------------------------------- doctor

def stale_docs(today):
    out = []
    for path in sorted(glob.glob(os.path.join(DOCS, "**", "*.md"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            dates = re.findall(r"Last verified\W+(\d{4}-\d{2}-\d{2})", f.read())
        if dates and (today - datetime.date.fromisoformat(min(dates))).days > STALE_DAYS:
            out.append(f"{os.path.relpath(path, DOCS)} ({min(dates)})")
    return out


def need_fields(items, fields, what):
    lost = [f for f in fields if any(f not in i for i in items)]
    if lost:
        raise CliError(f"{what} no longer returns {', '.join(lost)}")


def doctor(args):
    results = []

    def run(name, check):
        try:
            results.append({"check": name, "ok": True, "detail": check() or ""})
        except Exception as e:
            results.append({"check": name, "ok": False, "detail": f"{type(e).__name__}: {e}"})

    run("public API", lambda: api_client().get("/users/me") and "token works")
    run("browser session", lambda: f"signed in, web app {browser().version()}")
    if args.sheet:
        def probe():
            _, _, web, web_id, found = load_rules(args)
            need_fields([found], ("workflows", "currentGridColumns"), "GetWorkflowsBySheet")
            need_fields(found["workflows"], ("id", "name", "rootNode"), "a workflow")
            need_fields(found["currentGridColumns"], ("columnID", "gridColumnDataType"), "currentGridColumns")
            need_fields(web.grid_columns(web_id), ("id", "title"), "grid columns")
            return "replies have the fields these tools use"
        run("automation endpoints", probe)

    def docs():
        old = stale_docs(datetime.date.today())
        if old:
            raise CliError(f"not verified in {STALE_DAYS} days: {', '.join(old)}")
        return f"all verified within {STALE_DAYS} days"
    run("endpoint notes", docs)
    emit(args, results, lambda: ui.table(["Check", "Result", "Detail"],
         [[r["check"], "ok" if r["ok"] else "FAILED", r["detail"]] for r in results], limit=240))
    if not all(r["ok"] for r in results):
        ui.note("To repair a failed check, follow .claude/skills/smartsheet-maintain/SKILL.md")
        return 1


# ---------------------------------------------------------------- menu and entry point

MENU = [
    ("List sheets", ["list"], [("Name contains (blank for all)", "--search", False)]),
    ("Show a sheet's columns", ["show"], [("Sheet name, link or ID", None, True)]),
    ("Import a CSV into a new sheet", ["import"], [("CSV file", None, True), ("Sheet name (blank for the file name)", "--name", False),
                                                   ("Workspace (blank for the sandbox)", "--workspace", False)]),
    ("Add CSV rows to a sheet", ["import"], [("CSV file", None, True), ("Sheet name, link or ID", "--sheet", True)]),
    ("Show a sheet's rows", ["rows", "list"], [("Sheet name, link or ID", None, True), ("Only if (Status=Done, blank for all)", "--where", False)]),
    ("Preview a change to rows", ["rows", "update", "--dry-run"], [("Sheet name, link or ID", None, True),
        ("Which rows (Status=Open, Owner is blank)", "--where", True), ("Change to make (Status=Done)", "--set", True)]),
    ("Export a sheet", ["export", "--excel-safe"], [("Sheet name, link or ID", None, True), ("File (blank for <sheet name>.csv)", "-o", False)]),
    ("List a sheet's automations", ["automation", "list"], [("Sheet name, link or ID", None, True)]),
    ("Add an alert to a sheet", ["automation", "add"], [("Sheet name, link or ID", None, True), ("Rule name", "--name", True),
        ("When (added, changed:Status, date:Due Date@8, weekly:mon@8)", "--when", True),
        ("Only if (Status=Done, blank for always)", "--if", False), ("Contact column to alert", "--alert", True)]),
    ("Check that everything works", ["doctor"], []),
]


def menu(ask=input):
    print(ui.paint("\n  Smartsheet\n", "bold"))
    for i, (label, _, _) in enumerate(MENU, 1):
        print(f"  {ui.paint(str(i), 'cyan')}  {label}")
    choice = ask("\n  Choose a number, or press Enter to quit: ").strip()
    if not choice:
        return None
    if not choice.isdigit() or not 1 <= int(choice) <= len(MENU):
        raise CliError(f"'{choice}' is not on the menu")
    _, argv, questions = MENU[int(choice) - 1]
    argv, positional = list(argv), []
    for text, flag, required in questions:
        answer = ask(f"  {text}: ").strip()
        while required and not answer:
            answer = ask(f"  {text} (needed): ").strip()
        if answer and flag:
            argv.append(f"{flag}={answer}" if flag.startswith("--") else flag + answer)
        elif answer:
            positional.append(answer)
    argv += ["--"] + positional if positional else []
    ui.note(f"\n  smartsheet {shlex.join(argv)}\n")
    return argv


def parser():
    p = argparse.ArgumentParser(prog="smartsheet", description="Sheets, rows, CSV import and export, and automations. Run with no arguments for a menu.")
    sub = p.add_subparsers(dest="command", required=True)

    def add(to, name, run, text, dry=False):
        c = to.add_parser(name, help=text, description=text)
        c.set_defaults(run=run)
        c.add_argument("--json", action="store_true", help="print the result as JSON")
        if dry:
            c.add_argument("--dry-run", action="store_true", help="show what would happen and write nothing")
        return c

    add(sub, "setup", setup, "create the sandbox workspace and the settings folder")
    c = add(sub, "allow", allow, "let the tools write to an existing sheet or workspace")
    c.add_argument("kind", choices=("sheet", "workspace"))
    c.add_argument("ref", help="name or ID")
    c = add(sub, "list", list_sheets, "list sheets")
    c.add_argument("--search", default="", help="only names containing this")
    c = add(sub, "show", show, "show a sheet's columns")
    c.add_argument("sheet", help="name, link or ID")
    c = add(sub, "export", export, "save a sheet as CSV or JSON")
    c.add_argument("sheet", help="name, link or ID")
    c.add_argument("-o", "--output", default="", help="file to write, or - for the terminal")
    c.add_argument("--format", choices=("csv", "json"))
    c.add_argument("--display", action="store_true", help="values as Smartsheet shows them, such as $1,200.00")
    c.add_argument("--excel-safe", action="store_true", help="stop spreadsheet apps running text that starts with = + - or @")
    c.add_argument("--force", action="store_true", help="replace an existing file")
    c = add(sub, "import", import_csv, "load a CSV into a new or existing sheet", dry=True)
    c.add_argument("file")
    c.add_argument("--sheet", help="add rows to this sheet instead of creating one")
    c.add_argument("--name", help="name of the new sheet")
    c.add_argument("--workspace", help="allowed workspace for the new sheet (default: the sandbox)")
    c.add_argument("--type", action="append", default=[], metavar="COLUMN=TYPE", help=f"set a column type: {', '.join(tabular.CREATABLE)}")
    c.add_argument("--dates", choices=tuple(tabular.DATE_FORMATS), help="date order when the file is ambiguous")
    c.add_argument("--skip-rows", type=int, default=0, help="skip this many data rows, to continue a stopped import")
    edit = sub.add_parser("rows", help="list, change and delete rows").add_subparsers(dest="action", required=True)
    for name, run, text in (("list", rows_list, "list rows with their IDs"), ("update", rows_update, "change cells on the rows that match"),
                            ("delete", rows_delete, "delete the rows that match, and their child rows")):
        c = add(edit, name, run, text, dry=name != "list")
        c.add_argument("sheet", help="name, link or ID")
        c.add_argument("--where", action="append", default=[], help="'Status=Done', 'Status!=Done', 'Owner is blank', 'Done is checked'; repeat for 'and'")
        c.add_argument("--id", action="append", type=int, default=[], help="a row ID from 'rows list'; repeat for more")
        if name == "update":
            c.add_argument("--set", action="append", required=True, metavar="COLUMN=VALUE", help="new value, or 'Column=' to clear it; repeat for more")
        c.add_argument("--dates", choices=tuple(tabular.DATE_FORMATS), help="date order when a date is ambiguous")
        if name != "list":
            c.add_argument("--expect", metavar="CODE", help="the code the dry run printed; needed to write")
    rules = sub.add_parser("automation", help="list, add and delete a sheet's automations").add_subparsers(dest="action", required=True)
    c = add(rules, "list", rules_list, "list a sheet's automations")
    c.add_argument("sheet", help="name, link or ID")
    c = add(rules, "add", rules_add, "add an automation to a sheet", dry=True)
    c.add_argument("sheet", help="name, link or ID")
    c.add_argument("--name", required=True)
    c.add_argument("--when", action="append", required=True, help="added, changed, added-or-changed, changed:Column, changed:Column=Value, date:Column@8, weekly:mon@8")
    c.add_argument("--if", dest="conditions", action="append", default=[], help="'Status=Done', 'Status!=Done', 'Owner is blank', 'Owner is not blank', 'Done is checked', 'Modified not in last 14 days'")
    c.add_argument("--alert", action="append", default=[], help="contact column, or an email with --contact")
    c.add_argument("--record-date", metavar="COLUMN")
    c.add_argument("--assign", metavar="COLUMN=EMAIL")
    c.add_argument("--contact", action="append", default=[], metavar="EMAIL=ID")
    c.add_argument("--subject")
    c.add_argument("--message", help="can use {{Column Name}}")
    c.add_argument("--off", action="store_true", help="save it switched off")
    c.add_argument("--replace", action="store_true", help="replace the rule with this name")
    c = add(rules, "delete", rules_delete, "delete an automation, keeping a copy", dry=True)
    c.add_argument("sheet", help="name, link or ID")
    c.add_argument("id", type=int)
    c = add(sub, "doctor", doctor, "check access and look for endpoints that changed")
    c.add_argument("--sheet", help="also test the automation endpoints on this sheet (read-only)")
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if not argv and sys.stdin.isatty():
            argv = menu()
            if argv is None:
                return 0
        args = parser().parse_args(argv)
        return args.run(args) or 0
    except (CliError, tabular.DataError, automation.RuleError, rowedit.RowError, ss_api.ApiError, ss_api.Refused, WebError, WebRefused, OSError) as e:
        ui.fail(str(e))
        return 1
    except (KeyboardInterrupt, EOFError):
        print(file=sys.stderr)
        return 130
