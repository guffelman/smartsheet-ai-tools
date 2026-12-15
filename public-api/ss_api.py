"""Guarded client for the public Smartsheet API.

Reads go anywhere. A write is refused before any network call unless its sheet or workspace
is listed in targets.json. Tiers:
  sandbox  the sandbox workspace and the sheets created in it. No prompt.
  live     anything else listed. The target's name must be typed at the terminal.
A sheet that existed before this run is saved to logs/backups/ before its first write.
Each write is logged to logs/writes-<date>.log: time, tier, method, path, row count,
status. Cell values and the token are never logged.

Token: SS_TOKEN. Region: SS_REGION (us, eu, au or gov; us when not set). Files live under SS_HOME, or the current folder when it is not set.
"""
import datetime
import json
import os
import re
import time
import urllib.error
import urllib.request

HOSTS = {"us": "api.smartsheet.com", "eu": "api.smartsheet.eu", "au": "api.smartsheet.au", "gov": "api.smartsheetgov.com"}
ROOT = os.environ.get("SS_HOME", os.getcwd())
TARGETS = os.path.join(ROOT, "targets.json")
LOGS = os.path.join(ROOT, "logs")
SANDBOX_NAME = os.environ.get("SS_SANDBOX_NAME", "API_SANDBOX")
NEW_SHEET_TRIES = 10
NEW_SHEET_WAIT = 3


def web_log():
    """Today's write log, shared with writes made through the web app's own endpoints."""
    os.makedirs(LOGS, exist_ok=True)
    return os.path.join(LOGS, f"writes-{datetime.datetime.now():%Y-%m-%d}.log")


class Refused(Exception):
    """The write is outside targets.json, the typed confirmation did not match, or the region is unknown."""


def api_base():
    region = os.environ.get("SS_REGION", "").lower() or "us"
    if region not in HOSTS:
        raise Refused(f"SS_REGION is '{region}'; use one of {', '.join(HOSTS)}")
    return f"https://{HOSTS[region]}/2.0"


class ApiError(Exception):
    def __init__(self, status, body):
        self.status = status
        self.body = body
        super().__init__(f"HTTP {status}: {body.get('message', body)}")

    @property
    def code(self):
        return self.body.get("errorCode")


def load_targets():
    with open(TARGETS) as f:
        return json.load(f)


def save_targets(targets):
    with open(TARGETS, "w") as f:
        json.dump(targets, f, indent=2)
        f.write("\n")


def find_target(kind, obj_id, targets=None):
    """Return (tier, name) for a listed sheet or workspace ID, or None."""
    targets = targets or load_targets()
    for tier in ("sandbox", "live"):
        for name, listed in targets[tier].get(kind, {}).items():
            if str(listed) == str(obj_id):
                return tier, name
    return None


def write_target(path, targets=None):
    """Return (kind, id, tier, name) for a write path, or raise Refused."""
    m = re.match(r"^/(sheets|workspaces|folders)/(\d+)(/|$|\?)", path)
    if not m or ".." in path:
        raise Refused(f"write to {path} refused: not a sheet, folder or workspace path")
    kind, obj_id = m.group(1), m.group(2)
    found = find_target(kind, obj_id, targets)
    if not found:
        raise Refused(f"write to {kind[:-1]} {obj_id} refused: not in targets.json")
    return kind, obj_id, found[0], found[1]


def check_destination(body, targets=None):
    """Refuse a copy or move whose body sends data to an unlisted sheet or workspace."""
    if not isinstance(body, dict):
        return
    to_sheet = body.get("to", {}).get("sheetId")
    if to_sheet and not find_target("sheets", to_sheet, targets):
        raise Refused(f"move or copy of rows to sheet {to_sheet} refused: not in targets.json")
    if "destinationId" in body or "destinationType" in body:
        kinds = {"workspace": "workspaces", "folder": "folders"}
        kind = kinds.get(body.get("destinationType"))
        if not kind or not find_target(kind, body.get("destinationId"), targets):
            raise Refused(f"copy or move to {body.get('destinationType')} {body.get('destinationId')} "
                          "refused: destination must be a workspace or folder in targets.json")


def check_report(body, targets=None):
    """Refuse a report that lands outside, or reads from outside, targets.json."""
    check_destination(body["destination"], targets)
    kinds = {"sheet": "sheets", "workspace": "workspaces"}
    for asset in body["scope"]:
        if not find_target(kinds[asset["assetType"]], asset["assetId"], targets):
            raise Refused(f"report on {asset['assetType']} {asset['assetId']} refused: not in targets.json")


class Client:
    def __init__(self, token=None):
        self._base = api_base()
        self._token = token or os.environ["SS_TOKEN"]
        self._ready = set()

    def _call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        for attempt in range(6):
            req = urllib.request.Request(self._base + path, data=data, method=method, headers={
                "Authorization": "Bearer " + self._token, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                try:
                    err = json.load(e)
                except ValueError:
                    err = {"message": e.reason}
                # 4003 rate limit, 4004 another save on the same sheet is still in flight: both
                # mean the request was rejected. A bare 503 may follow a committed write, so
                # only a read is retried on it.
                rejected = e.code == 429 or err.get("errorCode") in (4003, 4004)
                if rejected or (e.code == 503 and method == "GET"):
                    last = ApiError(e.code, err)
                    time.sleep(15 * (attempt + 1))
                    continue
                raise ApiError(e.code, err)
        raise last

    def get(self, path):
        return self._call("GET", path)

    def _log(self, tier, method, path, rows, status):
        os.makedirs(LOGS, exist_ok=True)
        now = datetime.datetime.now()
        with open(os.path.join(LOGS, f"writes-{now:%Y-%m-%d}.log"), "a") as f:
            f.write(f"{now:%H:%M:%S}\t{tier}\t{method}\t{path}\trows={rows}\t{status}\n")

    def _prepare(self, kind, obj_id, tier, name):
        if (kind, obj_id) in self._ready:
            return
        if tier != "sandbox":
            with open("/dev/tty", "r+") as tty:
                tty.write(f"Live write to {kind[:-1]} '{name}' ({obj_id}). Type its name to continue: ")
                tty.flush()
                if tty.readline().strip() != name:
                    raise Refused(f"confirmation for '{name}' did not match")
        if kind == "sheets":
            snap = self.get(f"/sheets/{obj_id}?include=attachments,discussions&level=2")
            os.makedirs(os.path.join(LOGS, "backups"), exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            with open(os.path.join(LOGS, "backups", f"{obj_id}-{stamp}.json"), "w") as f:
                json.dump(snap, f)
        self._ready.add((kind, obj_id))

    def write(self, method, path, body=None, rows=0):
        kind, obj_id, tier, name = write_target(path)
        check_destination(body)
        self._prepare(kind, obj_id, tier, name)
        return self._logged(tier, method, path, body, rows)

    def authorize_sheet(self, sheet_id):
        """Apply the write rules to a sheet that is about to be changed another way."""
        self._prepare(*write_target(f"/sheets/{sheet_id}"))

    def _logged(self, tier, method, path, body, rows):
        try:
            out = self._call(method, path, body)
        except ApiError as e:
            self._log(tier, method, path, rows, f"error {e.status}/{e.code}")
            raise
        except OSError as e:
            self._log(tier, method, path, rows, f"no response ({type(e).__name__}); may have applied")
            raise
        self._log(tier, method, path, rows, "ok")
        return out

    def ensure_sandbox(self):
        """Return the listed sandbox workspace, or create it. The one write that has no
        listed target yet. An unlisted workspace of that name is never adopted."""
        targets = load_targets()
        listed = targets["sandbox"]["workspaces"].get(SANDBOX_NAME)
        if listed:
            return listed
        found = [w for w in self.get("/workspaces?includeAll=true")["data"] if w["name"] == SANDBOX_NAME]
        if found:
            raise Refused(f"a workspace named {SANDBOX_NAME} ({found[0]['id']}) exists but is not in "
                          "targets.json; add it by hand if it is the test workspace")
        ws_id = self._logged("sandbox", "POST", "/workspaces", {"name": SANDBOX_NAME}, 0)["result"]["id"]
        targets["sandbox"]["workspaces"][SANDBOX_NAME] = ws_id
        save_targets(targets)
        return ws_id

    def create_sheet(self, workspace_id, body):
        """Create a sheet in a listed workspace and list it under the same tier."""
        out = self.write("POST", f"/workspaces/{workspace_id}/sheets", body)["result"]
        targets = load_targets()
        tier = find_target("workspaces", workspace_id, targets)[0]
        targets[tier]["sheets"][out["name"]] = out["id"]
        save_targets(targets)
        self._ready.add(("sheets", str(out["id"])))
        self._wait_readable(out["id"])
        return out

    def _wait_readable(self, sheet_id):
        """A new sheet can answer 404 for a few seconds; a row write in that window is lost."""
        for _ in range(NEW_SHEET_TRIES):
            try:
                return self.get(f"/sheets/{sheet_id}?pageSize=1")
            except ApiError as e:
                if e.status != 404:
                    raise
                time.sleep(NEW_SHEET_WAIT)
        raise ApiError(404, {"message": f"new sheet {sheet_id} still not readable"})

    def create_report(self, body):
        """Create a report in a listed workspace over listed sheets or workspaces."""
        check_report(body)
        dest = body["destination"]
        kind = {"workspace": "workspaces", "folder": "folders"}[dest["destinationType"]]
        tier = find_target(kind, dest["destinationId"])[0]
        if tier != "sandbox":
            raise Refused("reports are only created in the sandbox tier")
        out = self._logged(tier, "POST", "/reports", body, 0)["result"]
        targets = load_targets()
        targets[tier].setdefault("reports", {})[out["name"]] = out["id"]
        save_targets(targets)
        return out

    def create_folder(self, workspace_id, name):
        """Create a folder in a listed workspace and list it under the same tier."""
        out = self.write("POST", f"/workspaces/{workspace_id}/folders", {"name": name})["result"]
        return self._list("workspaces", workspace_id, "folders", name, out["id"])

    def create_subfolder(self, parent_id, name, listed_as):
        """Create a folder inside a listed folder. `listed_as` is its key in targets.json."""
        out = self.write("POST", f"/folders/{parent_id}/folders", {"name": name})["result"]
        return self._list("folders", parent_id, "folders", listed_as, out["id"])

    def create_sheet_in_folder(self, folder_id, body):
        """Create a sheet in a listed folder and list it under the same tier."""
        out = self.write("POST", f"/folders/{folder_id}/sheets", body)["result"]
        self._list("folders", folder_id, "sheets", out["name"], out["id"])
        self._ready.add(("sheets", str(out["id"])))
        self._wait_readable(out["id"])
        return out

    def _list(self, parent_kind, parent_id, kind, name, new_id):
        targets = load_targets()
        tier = find_target(parent_kind, parent_id, targets)[0]
        targets[tier].setdefault(kind, {})[name] = new_id
        save_targets(targets)
        return new_id

    def delete_report(self, name):
        """Delete a report this project created, by its name in targets.json."""
        targets = load_targets()
        report_id = targets["sandbox"]["reports"].pop(name)
        self._logged("sandbox", "DELETE", f"/reports/{report_id}", None, 0)
        save_targets(targets)
