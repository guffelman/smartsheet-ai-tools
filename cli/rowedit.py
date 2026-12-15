"""Choosing rows and working out changes to them. No network calls."""
import hashlib
import json
import re

import tabular


class RowError(Exception):
    pass


def _split(text, columns, pattern, example):
    """Split 'Column<rest>'. The longest title wins, because a title can hold spaces and '='."""
    for c in sorted(columns, key=lambda c: -len(c["title"])):
        m = text.startswith(c["title"]) and re.fullmatch(pattern, text[len(c["title"]):], re.S | re.I)
        if m:
            return c, m
    raise RowError(f"'{text}' should look like {example}, with a column title exactly as the sheet has it")


def _cell(row, column):
    return next((c for c in row["cells"] if c["columnId"] == column["id"]), {})


def _text(cell, column):
    value = tabular.cell_value(cell)
    if column["type"] == "CHECKBOX" and value is None:
        value = False
    return tabular.csv_text(value)


def parse_where(text, columns, dates=None):
    """A test for one row from 'Status=Done', 'Status!=Done', 'Owner is blank' or 'Done is checked'."""
    column, m = _split(text.strip(), columns, r"\s*(!=|=)\s*(.*)|\s+is\s+(not\s+)?(blank|checked)", "'Status=Done' or 'Owner is blank'")
    op, want, negated, state = m.groups()
    if state:
        if state.lower() == "checked":
            if column["type"] != "CHECKBOX":
                raise RowError(f"'{column['title']}' is not a checkbox column")
            hit = lambda row: _text(_cell(row, column), column) == "true"
        elif column["type"] == "CHECKBOX":
            raise RowError(f"'{column['title']}' is a checkbox; use 'is checked' or 'is not checked'")
        else:
            hit = lambda row: _text(_cell(row, column), column) == ""
        return (lambda row: not hit(row)) if negated else hit
    if not want:
        raise RowError(f"use '{column['title']} is blank' to match empty cells")
    if column["type"] in ("DATETIME", "ABSTRACT_DATETIME"):
        raise RowError(f"'{column['title']}' holds a date and time, which can't be matched by value")
    if column["type"] in ("DATE", "CHECKBOX"):
        want = tabular.csv_text(tabular.convert(column["title"], column["type"], [want], dates)[0])
    number = float(want) if tabular.is_number(want) else None

    def same(row):
        cell = _cell(row, column)
        held = cell.get("value")
        if number is not None and isinstance(held, (int, float)) and not isinstance(held, bool):
            return held == number
        shown = (_text(cell, column), str(cell.get("displayValue") or ""))
        return want.casefold() in [s.casefold() for s in shown]
    return same if op == "=" else lambda row: not same(row)


def select(sheet, where, ids, dates=None):
    """Rows that match every filter, limited to `ids` when given."""
    tests = [parse_where(w, sheet["columns"], dates) for w in where]
    missing = set(ids) - {r["id"] for r in sheet["rows"]}
    if missing:
        raise RowError(f"not rows on '{sheet['name']}': {', '.join(map(str, sorted(missing)))}")
    return [r for r in sheet["rows"] if (not ids or r["id"] in ids) and all(t(r) for t in tests)]


def parse_set(changes, columns, dates=None):
    """[(column, value)] from 'Status=Done'. An empty value clears the cell."""
    out = []
    for text in changes:
        column, m = _split(text.strip(), columns, r"\s*=\s*(.*)", "'Status=Done'")
        if column.get("formula") or column.get("systemColumnType"):
            raise RowError(f"Smartsheet fills '{column['title']}' itself, so it can't be set")
        if any(column is c for c, _ in out):
            raise RowError(f"'{column['title']}' is set twice")
        if len(m[1]) > tabular.MAX_TEXT:
            raise RowError(f"the value for '{column['title']}' is longer than {tabular.MAX_TEXT} characters")
        value = tabular.convert(column["title"], column["type"], [m[1]], dates)[0]
        out.append((column, "" if value is None else value))
    return out


def check_replaceable(rows, changes):
    """Refuse to replace a formula or a cell link with a plain value."""
    for column, _ in changes:
        held = [r["rowNumber"] for r in rows if _cell(r, column).get("formula") or _cell(r, column).get("linkInFromCell")]
        if held:
            raise RowError(f"'{column['title']}' holds a formula or cell link in row {', '.join(map(str, held[:10]))}; change those in Smartsheet")


def plan_code(action, sheet, rows, changes=()):
    """Row count plus a digest of the exact rows, what they hold now and the change, so a write can be tied to its preview."""
    plan = [action, sheet["id"], [[r["id"], r.get("parentId"), sorted(r["cells"], key=lambda c: c["columnId"])] for r in rows],
            [[c["id"], v] for c, v in changes]]
    return f"{len(rows)}-{hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:8]}"


def update_bodies(rows, changes):
    return [{"id": r["id"], "cells": [{"columnId": c["id"], "value": v} for c, v in changes]} for r in rows]


def not_saved(sheet, ids, changes):
    """Row IDs whose cells do not hold the new values."""
    rows = {r["id"]: r for r in sheet["rows"]}
    blank = lambda column: "false" if column["type"] == "CHECKBOX" else ""
    return [i for i in ids if i not in rows or any(
        _text(_cell(rows[i], c), c) != (tabular.csv_text(v) or blank(c)) for c, v in changes)]


def with_children(sheet, rows):
    """(every row a delete would remove, the topmost rows to name in the request)."""
    chosen, gone, top = {r["id"] for r in rows}, set(), []
    for r in sheet["rows"]:  # a parent always comes before its children
        under = r.get("parentId") in gone
        if under or r["id"] in chosen:
            gone.add(r["id"])
            if not under:
                top.append(r["id"])
    return [r for r in sheet["rows"] if r["id"] in gone], top
