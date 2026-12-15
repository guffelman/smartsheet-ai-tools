"""Build sheet automation rules from short text. Only shapes proven in docs/private-api are offered."""
import datetime
import json
import re

DAY_MS = 86400000
WEEKLY, MONDAY = 3, 1
CONTACT_COLUMN, PERSON = 1, 2
NO_VALUE = {"is blank": 111, "is not blank": 112, "is checked": 117}
CONTACT_TYPES = ("CONTACT_LIST", "MULTI_CONTACT_LIST")
FROM_AUTOMATION = json.dumps({"version": "1", "fromCustomization": {"fromType": "AUTOMATION"}}, separators=(",", ":"))


class RuleError(Exception):
    pass


class Columns:
    """A sheet's columns by title, with web app IDs. Remembers which ones a rule used."""

    def __init__(self, public, web_columns, grid):
        kinds = {c["title"]: c["type"] for c in public}
        data_types = {int(g["columnID"]): g["gridColumnDataType"] for g in grid}
        self.by_title = {c["title"]: {"id": int(c["id"]), "type": kinds.get(c["title"]), "data": data_types.get(int(c["id"]))}
                         for c in web_columns}
        self.used = {}

    def id(self, title, kinds=None):
        col = self.by_title.get(title)
        if not col:
            raise RuleError(f"no column named '{title}'. Columns: {', '.join(self.by_title)}")
        if kinds and col["type"] not in kinds:
            raise RuleError(f"'{title}' is a {col['type']} column; this needs {' or '.join(kinds)}")
        if col["data"] is None:
            raise RuleError(f"Smartsheet gave no data type for '{title}'")
        self.used[col["id"]] = col["data"]
        return col["id"]


def _hour(text):
    hour = int(text) if text.isdigit() else -1
    if not 0 <= hour <= 23:
        raise RuleError(f"'{text}' is not an hour from 0 to 23")
    return hour


def _trigger(whens, cols, today):
    out = {"type": "DmRowChangeTrigger_v1", "added": False, "changed": False, "deleted": False,
           "changeCriteriaList": [], "columnId": 0, "daysAfter": 0, "triggerTimestamp": 0}
    if len(whens) > 1 and not all(w.startswith("changed:") for w in whens):
        raise RuleError("only 'changed:<column>' can be given more than once")
    for when in whens:
        kind, _, rest = when.partition(":")
        if when in ("added", "changed", "added-or-changed"):
            out.update(added="added" in when, changed="changed" in when)
        elif kind == "changed" and rest:
            title, value = rest, None
            if rest not in cols.by_title and "=" in rest:
                title, value = (p.strip() for p in rest.rsplit("=", 1))
            change = {"columnID": cols.id(title), "type": "DmCellChangeCriteria_v1"}
            if value:
                change["values"] = [{"displayValue": value, "numericValue": None}]
            out["changed"] = True
            out["changeCriteriaList"].append(change)
        elif kind == "date" and rest:
            title, _, hour = rest.rpartition("@") if "@" in rest else (rest, "", "8")
            out.update(type="DmDateColumnTrigger_v1", columnId=cols.id(title, ("DATE",)), hourOfDay=_hour(hour))
        elif kind == "weekly":
            day, _, hour = rest.partition("@")
            if day != "mon":
                raise RuleError("only 'weekly:mon@<hour>' is known to work; other days have not been captured yet")
            out.update(type="DmDateRecurrenceTrigger_v1", hourOfDay=_hour(hour or "8"), repeatEvery=1,
                       repeatEveryFrequency=WEEKLY, repeatOn={"frequency": WEEKLY, "daysOfWeek": [MONDAY]},
                       startsOn=today, triggerTimestamp=today + DAY_MS)
        else:
            raise RuleError(f"can't read --when '{when}'")
    return out


def _condition(text, cols):
    for label, operator in NO_VALUE.items():
        if text.endswith(" " + label):
            return {"columnID": cols.id(text[:-len(label)].strip()), "operator": operator, "type": "zeroValue_v1"}
    m = re.fullmatch(r"(.+) not in last (\d+) days", text)
    if m:
        title, operator, value = m.group(1), 130, m.group(2)
    else:
        m = re.fullmatch(r"(.+?)\s*(!=|=)\s*(.+)", text)
        if not m:
            raise RuleError(f"can't read --if '{text}'")
        title, operator, value = m.group(1), {"=": 119, "!=": 120}[m.group(2)], m.group(3)
    shown = {"displayValue": value}
    if re.fullmatch(r"0|[1-9]\d{0,14}", value):
        shown["numericValue"] = int(value)
    return {"columnID": cols.id(title), "operator": operator, "type": "oneValue_v1", "values": [shown]}


def _person(email, contacts):
    if email not in contacts:
        raise RuleError(f"need the contact ID for {email}: pass --contact {email}=<id>. "
                        "Find it with 'smartsheet automation list <sheet> --json' on a sheet whose rule already uses that person.")
    return int(contacts[email])


def _action(cols, alert, record_date, assign, contacts, subject, message):
    if sum(map(bool, (alert, record_date, assign))) != 1:
        raise RuleError("give exactly one action: --alert, --record-date or --assign")
    if (subject or message) and not alert:
        raise RuleError("--subject and --message only go with --alert")
    if record_date:
        return {"type": "DmRecordADate_v1", "columnConfigs": [{"columnId": cols.id(record_date, ("DATE",))}]}
    if assign:
        title, _, email = assign.rpartition("=")
        return {"type": "DmAssignPeople_v1", "columnConfigs": [{
            "columnId": cols.id(title, CONTACT_TYPES), "emailIds": [_person(email, contacts)],
            "emailAddresses": [email], "appendToMultiselect": False}]}
    people = [{"id": _person(who, contacts), "email": who, "type": PERSON} if "@" in who and who not in cols.by_title
              else {"id": cols.id(who, CONTACT_TYPES), "type": CONTACT_COLUMN} for who in alert]
    out = {"type": "DmEmailRecipient_v1", "notificationCustomizationJson": FROM_AUTOMATION,
           "notificationCustomizationJsonSanitized": FROM_AUTOMATION, "includeAttachments": True, "includeComments": True,
           "includeMessageOnly": False, "readOnlyRecipients": False, "recipients": people}
    if subject:
        out["subject"] = subject
    if message:
        out["message"] = message
    return out


def build(sheet_id, name, when, cols, conditions=(), alert=(), record_date=None, assign=None, contacts=None,
          subject=None, message=None, enabled=True, existing_id=None, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    today = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)
    trigger = _trigger(when, cols, today)
    tests = [_condition(c, cols) for c in conditions]
    child = {"type": "DmGeneralActionNode", "id": None,
             "action": _action(cols, alert, record_date, assign, contacts or {}, subject, message)}
    if tests:
        child = {"type": "DmIfElseNode", "id": None, "conditionNodes": [{
            "type": "DmConditionNode", "id": None, "logicalOperator": 0, "conditions": tests, "childNode": child}]}
    return {"id": existing_id, "sheetID": sheet_id, "name": name, "enabled": enabled, "frequency": 1, "optOutList": [],
            "sheetColumns": [{"columnID": i, "gridColumnDataType": t} for i, t in cols.used.items()],
            "rootNode": {"type": "DmRootNode", "id": None, "trigger": trigger, "childNode": child}}


def _find(node, key):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            else:
                yield from _find(v, key)
    elif isinstance(node, list):
        for item in node:
            yield from _find(item, key)


def _plain(node):
    """The server drops zero, false and empty fields, returns whole numbers as floats, and moves start times."""
    if isinstance(node, list):
        return [_plain(n) for n in node]
    if isinstance(node, float) and node.is_integer():
        return int(node)
    if not isinstance(node, dict):
        return node
    return {k: _plain(v) for k, v in node.items() if v and k not in ("triggerTimestamp", "startsOn")}


def shape(flow):
    """What a rule does, without server-added fields, so a saved rule can be compared with what was sent."""
    root = flow["rootNode"]
    actions = list(_find(root, "action"))
    return json.dumps({
        "enabled": bool(flow.get("enabled")), "trigger": _plain(root["trigger"]),
        "conditions": [_plain(c) for c in _find(root, "conditions")], "actions": [a["type"] for a in actions],
        "recipients": [{k: int(r[k]) for k in ("id", "type")} for rs in _find(actions, "recipients") for r in rs],
        "columns": [int(c["columnId"]) for cs in _find(actions, "columnConfigs") for c in cs]}, sort_keys=True)


TRIGGERS = {"DmDateColumnTrigger_v1": "on a date", "DmDateRecurrenceTrigger_v1": "on a schedule", "DmDateTrigger_v1": "once, on a date"}
ACTIONS = {"DmEmailRecipient_v1": "alert", "DmRecordADate_v1": "record date", "DmAssignPeople_v1": "assign"}


def describe(flow):
    root = flow["rootNode"]
    t = root["trigger"]
    when = TRIGGERS.get(t["type"]) or " or ".join(k for k in ("added", "changed", "deleted") if t.get(k)) or t["type"]
    return when, ", ".join(ACTIONS.get(a["type"], a["type"]) for a in _find(root, "action"))
