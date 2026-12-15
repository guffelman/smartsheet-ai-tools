"""Call the Smartsheet web app's own endpoints from a signed-in browser tab.

The request runs inside the tab (agent-browser eval), so the session cookie and the anti-forgery
value stay in the browser. Nothing here reads, prints or stores them.

Reads go anywhere the signed-in user can see. A write is refused unless what it names is
allowed: `allowed_sheets` (web app sheet IDs) for workflows, `allowed_workspaces` (web app
workspace IDs) and `allowed_assets` (public API IDs of sheets and reports) for collections.
With `write_log` set, each write is appended to that file: time, method, path, status. Never
bodies.

See docs/private-api/ for the endpoint reference.
"""
import datetime
import json
import os
import subprocess

WEBOP = "/b/home?formName=webop&formAction={action}&to=68000"
READS = {"GetWorkflowsBySheet"}
HOSTS = {"us": "app.smartsheet.com", "eu": "app.smartsheet.eu", "au": "app.smartsheet.au", "gov": "app.smartsheetgov.com"}

FETCH_JS = """(async () => {
  if (location.host !== %(host)s || !window.clientState || !window.clientState.sessionKey)
    return JSON.stringify({status: 0, text: 'tab is not on a signed-in Smartsheet page for this region'});
  const init = {method: %(method)s, headers: {'Accept': 'application/json', 'x-smar-xsrf': window.clientState.sessionKey}};
  const body = %(body)s;
  if (body !== null) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  const path = %(path)s;
  if (path.startsWith('/2.0/')) init.headers['x-smar-trace-id'] = crypto.randomUUID();
  const versioned = path.startsWith('/b/home') ? path + '&ss_v=' + encodeURIComponent(window.clientState.version) : path;
  const r = await fetch(versioned, init);
  return JSON.stringify({status: r.status, text: await r.text()});
})()"""


def web_host():
    region = os.environ.get("SS_REGION", "").lower() or "us"
    if region not in HOSTS:
        raise WebError(f"SS_REGION is '{region}'; use one of {', '.join(HOSTS)}")
    return HOSTS[region]


def _sheets(node):
    """Every sheet in an ancestry reply. A sheet inside a folder is nested under `folders`."""
    yield from node.get("sheets", [])
    for folder in node.get("folders", []):
        yield from _sheets(folder)


class Refused(Exception):
    """The write names a sheet that is not in allowed_sheets."""


class WebError(Exception):
    pass


class WebApp:
    def __init__(self, session, allowed_sheets=(), allowed_workspaces=(), allowed_assets=(), write_log=None):
        self.session = session
        self.write_log = write_log
        self.allowed = {int(s) for s in allowed_sheets}
        self.workspaces = {int(w) for w in allowed_workspaces}
        self.assets = {int(a) for a in allowed_assets}

    def _eval(self, js, timeout):
        """Run JavaScript in the session's tab. agent-browser starts a browser for an unknown session, so that is refused first."""
        run = lambda *argv: subprocess.run(["agent-browser", *argv], capture_output=True, text=True, timeout=timeout)
        try:
            found = run("session", "list", "--json")
        except FileNotFoundError:
            raise WebError("agent-browser is not installed; automations need it (https://github.com/vercel-labs/agent-browser)")
        if found.returncode or self.session not in json.loads(found.stdout)["data"]["sessions"]:
            raise WebError(f"no open browser session named '{self.session}'. Open one and sign in: "
                           f"agent-browser --session {self.session} --headed open https://{web_host()}")
        return run("--session", self.session, "eval", js)

    def _fetch(self, method, path, body=None):
        js = FETCH_JS % {"host": json.dumps(web_host()), "method": json.dumps(method), "path": json.dumps(path), "body": json.dumps(body)}
        run = self._eval(js, 120)
        if run.returncode:
            raise WebError(f"browser call failed: {run.stderr.strip()[:300]}")
        reply = json.loads(json.loads(run.stdout))
        if self.write_log and method != "GET" and not any(f"formAction={a}&" in path for a in READS):
            with open(self.write_log, "a") as f:
                f.write(f"{datetime.datetime.now():%H:%M:%S}\tweb\t{method}\t{path}\tstatus {reply['status']}\n")
        if reply["status"] not in (200, 201, 204):
            raise WebError(f"HTTP {reply['status']}: {reply['text'][:300]}")
        return json.loads(reply["text"]) if reply["text"] else {}

    def rest(self, method, path):
        """A read on the web app's REST family, for example /2.0/solutions/sheets/<token>/ancestry."""
        if method != "GET":
            raise Refused("rest() only reads; add a guarded method for a write")
        return self._fetch(method, path)

    def webop(self, action, body):
        """POST a /b/home form action that takes a JSON body. Raises on a non-zero errorCode."""
        if action not in READS:
            self._check_save(action, body)
        return self._checked(action, body)

    def _check_save(self, action, body):
        if action != "SaveWorkflow" or set(body) != {"workflow"}:
            raise Refused(f"{action} refused: webop() only writes a SaveWorkflow body holding just `workflow`")
        workflow = body["workflow"]
        sheet_id = int(workflow.get("sheetID") or 0)
        if sheet_id not in self.allowed:
            raise Refused(f"{action} refused: its sheet is not in allowed_sheets")
        if workflow.get("id") is not None and workflow["id"] not in {f["id"] for f in self.workflows(sheet_id)["workflows"]}:
            raise Refused(f"{action} refused: workflow {workflow['id']} is not on sheet {sheet_id}")

    def _checked(self, action, body):
        out = self._fetch("POST", WEBOP.format(action=action), body)
        if out.get("errorCode") or not out.get("serverStatus"):
            raise WebError(f"{action}: errorCode {out.get('errorCode')} {out.get('errors')}")
        return out.get("data", {})

    def version(self):
        """The web app version of the signed-in tab."""
        host = web_host()
        js = f"location.host === {json.dumps(host)} && window.clientState && window.clientState.sessionKey ? String(window.clientState.version) : ''"
        run = self._eval(js, 60)
        found = json.loads(run.stdout) if not run.returncode and run.stdout.strip() else ""
        if not found:
            raise WebError(f"no signed-in {host} tab in this browser session")
        return found

    def sheets_near(self, permalink_token):
        """Every sheet in the workspace that holds this one."""
        return list(_sheets(self.workspace_tree(permalink_token)))

    def sheet_id(self, permalink_token, name):
        """The web app ID of a sheet, from the token at the end of its permalink."""
        tree = self.rest("GET", f"/2.0/solutions/sheets/{permalink_token}/ancestry")
        return next(s["id"] for s in _sheets(tree) if s["name"] == name)

    def workflows(self, sheet_id):
        """Every automation workflow on a sheet, plus its columns in grid order."""
        return self.webop("GetWorkflowsBySheet", {"sheetId": sheet_id})

    def save_workflow(self, workflow):
        """Create a workflow (id None) or replace one (id set)."""
        return self.webop("SaveWorkflow", {"workflow": workflow})

    def delete_workflow(self, sheet_id, workflow_id):
        """Delete one workflow. The call names no sheet, so the workflow is first matched to an allowed one."""
        if int(sheet_id) not in self.allowed:
            raise Refused("DeleteWorkflow refused: its sheet is not in allowed_sheets")
        if workflow_id not in {f["id"] for f in self.workflows(sheet_id)["workflows"]}:
            raise Refused(f"DeleteWorkflow refused: workflow {workflow_id} is not on sheet {sheet_id}")
        return self._checked("DeleteWorkflow", {"workflowID": workflow_id})

    def grid_columns(self, sheet_id):
        """A sheet's columns with their web app IDs and titles."""
        return self.rest("GET", f"/2.0/grids/{sheet_id}/columns")["columns"]

    def workspace_tree(self, permalink_token):
        """The workspace holding a sheet: its web app ID and its sheets."""
        return self.rest("GET", f"/2.0/solutions/sheets/{permalink_token}/ancestry")

    def collection(self, collection_id):
        return self.rest("GET", f"/2.0/solutions/collections/{collection_id}")

    def create_collection(self, workspace_id, name):
        """Create an empty collection in an allowed workspace. Returns its ID."""
        if int(workspace_id) not in self.workspaces:
            raise Refused("create collection refused: its workspace is not in allowed_workspaces")
        body = {"solutionId": str(workspace_id), "name": name}
        return self._fetch("POST", "/2.0/solutions/collections", body)["collectionId"]

    def add_pages(self, collection_id, pages):
        """Add sheets or reports to a collection. Each page: {"name", "id" (public API ID), "kind"}."""
        if int(self.collection(collection_id)["solutionDetails"]["id"]) not in self.workspaces:
            raise Refused("add pages refused: the collection is not in an allowed workspace")
        outside = [p["name"] for p in pages if int(p["id"]) not in self.assets]
        if outside:
            raise Refused(f"add pages refused: not in allowed_assets: {', '.join(outside)}")
        body = {"pages": [{"name": p["name"], "maskedObjectId": p["id"], "assetType": p["kind"], "type": "ASSET"}
                          for p in pages]}
        return self._fetch("POST", f"/2.0/solutions/collections/{collection_id}/pages", body)["pages"]

    def delete_collection(self, collection_id):
        """Delete a collection in an allowed workspace. Its sheets and reports are not deleted."""
        if int(self.collection(collection_id)["solutionDetails"]["id"]) not in self.workspaces:
            raise Refused("delete collection refused: it is not in an allowed workspace")
        return self._fetch("DELETE", f"/2.0/solutions/collections/{collection_id}")

    def add_link(self, collection_id, name, url):
        """Add a web link page to a collection in an allowed workspace."""
        if int(self.collection(collection_id)["solutionDetails"]["id"]) not in self.workspaces:
            raise Refused("add link refused: the collection is not in an allowed workspace")
        body = {"pages": [{"name": name, "url": url, "type": "WWW"}]}
        return self._fetch("POST", f"/2.0/solutions/collections/{collection_id}/pages", body)["pages"]

    def forms(self, sheet_id):
        return self.rest("GET", f"/2.0/grids/{sheet_id}/forms")

    def create_form(self, sheet_id):
        """Create a form on an allowed sheet. It is live at once with every column as a field."""
        if int(sheet_id) not in self.allowed:
            raise Refused("create form refused: its sheet is not in allowed_sheets")
        return self._fetch("POST", f"/2.0/grids/{sheet_id}/forms", {})
