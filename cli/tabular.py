"""CSV to Smartsheet columns and cells, and back."""
import csv
import datetime
import re

MAX_COLUMNS, MAX_ROWS, MAX_CELLS, MAX_TEXT, MAX_TITLE = 400, 20000, 500000, 4000, 50
CREATABLE = ("TEXT_NUMBER", "DATE", "CHECKBOX", "CONTACT_LIST", "PICKLIST")
BOOLEANS = {"true": True, "false": False}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?")
DATE_FORMATS = {"ymd": "%Y-%m-%d", "mdy": "%m/%d/%Y", "dmy": "%d/%m/%Y"}


class DataError(Exception):
    pass


def read_csv(path):
    """Return (headers, rows). Blank rows are dropped and short rows padded."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            lines = list(csv.reader(f, delimiter="\t" if path.lower().endswith(".tsv") else ",", strict=True))
    except UnicodeDecodeError:
        raise DataError(f"{path} is not UTF-8. Save it as 'CSV UTF-8' and try again.")
    except csv.Error as e:
        raise DataError(f"{path} is not a valid CSV: {e}")
    if not lines:
        raise DataError(f"{path} is empty")
    headers = [h.strip() for h in lines[0]]
    rows = []
    for n, line in enumerate(lines[1:], 2):
        if len(line) > len(headers):
            raise DataError(f"record {n} has {len(line)} values but there are {len(headers)} columns")
        cells = [c.strip() for c in line] + [""] * (len(headers) - len(line))
        if any(cells):
            rows.append(cells)
    check(headers, rows)
    return headers, rows


def check(headers, rows):
    if "" in headers:
        raise DataError(f"column {headers.index('') + 1} has no title")
    seen = set()
    for h in headers:
        if h.lower() in seen:
            raise DataError(f"two columns are named '{h}'")
        seen.add(h.lower())
        if len(h) > MAX_TITLE:
            raise DataError(f"column title '{h}' is longer than {MAX_TITLE} characters")
    if len(headers) > MAX_COLUMNS or len(rows) > MAX_ROWS or len(headers) * len(rows) > MAX_CELLS:
        raise DataError(f"too large for one sheet: {len(rows)} rows by {len(headers)} columns")
    for n, row in enumerate(rows, 1):
        for title, value in zip(headers, row):
            if len(value) > MAX_TEXT:
                raise DataError(f"data row {n}, '{title}': longer than {MAX_TEXT} characters")


def parse_date(text, order):
    try:
        return datetime.datetime.strptime(text, DATE_FORMATS[order]).date().isoformat()
    except ValueError:
        return None


def date_order(values):
    """The one date order that fits every value, or None when none or more than one does."""
    fits = [o for o in DATE_FORMATS if all(parse_date(v, o) for v in values)]
    return fits[0] if len(fits) == 1 else None


def is_number(text):
    return bool(NUMBER.fullmatch(text)) and len(re.sub(r"\D", "", text)) <= 15


def guess_type(values, dates=None):
    values = [v for v in values if v]
    if not values:
        return "TEXT_NUMBER"
    if all(v.lower() in BOOLEANS for v in values):
        return "CHECKBOX"
    if date_order(values) or (dates and all(parse_date(v, dates) for v in values)):
        return "DATE"
    if all(EMAIL.fullmatch(v) for v in values):
        return "CONTACT_LIST"
    return "TEXT_NUMBER"


def new_columns(headers, rows, overrides=None, dates=None):
    """Column definitions for a new sheet. The first column is the primary one, which must be text."""
    overrides = overrides or {}
    for title, kind in overrides.items():
        if title not in headers:
            raise DataError(f"--type names '{title}', which is not a column in the file")
        if kind not in CREATABLE:
            raise DataError(f"unknown type {kind}; use one of {', '.join(CREATABLE)}")
    if overrides.get(headers[0], "TEXT_NUMBER") != "TEXT_NUMBER":
        raise DataError(f"'{headers[0]}' is the primary column, which has to be TEXT_NUMBER")
    out = []
    for i, title in enumerate(headers):
        values = [r[i] for r in rows]
        kind = "TEXT_NUMBER" if i == 0 else overrides.get(title) or guess_type(values, dates)
        col = {"title": title, "type": kind}
        if i == 0:
            col["primary"] = True
        if kind == "PICKLIST":
            col["options"] = list(dict.fromkeys(v for v in values if v))
        out.append(col)
    return out


def convert(title, kind, values, dates=None):
    """Turn one column of text into cell values. Blank stays None."""
    present = [v for v in values if v]
    if kind == "DATE":
        order = dates or date_order(present)
        if present and not order:
            raise DataError(f"'{title}': can't tell the date order; pass --dates mdy, dmy or ymd")
        one = lambda v: parse_date(v, order)
    elif kind == "CHECKBOX":
        one = lambda v: BOOLEANS.get(v.lower())
    elif kind == "TEXT_NUMBER" and all(is_number(v) for v in present):
        one = lambda v: float(v) if "." in v else int(v)
    elif kind in ("TEXT_NUMBER", "PICKLIST", "CONTACT_LIST"):
        one = lambda v: v
    else:
        raise DataError(f"'{title}' is a {kind} column, which these tools can't fill")
    out = []
    for n, v in enumerate(values, 1):
        value = one(v) if v else None
        if v and value is None:
            raise DataError(f"data row {n}, '{title}': '{v}' is not a valid {kind}")
        out.append(value)
    return out


def to_rows(headers, rows, columns, dates=None):
    """API row bodies. `columns` maps a title to the sheet's column."""
    filled = [convert(h, columns[h]["type"], [r[i] for r in rows], dates) for i, h in enumerate(headers)]
    ids = [columns[h]["id"] for h in headers]
    return [{"toBottom": True, "cells": [{"columnId": c, "value": v} for c, v in zip(ids, line) if v is not None]}
            for line in zip(*filled)]


def cell_value(cell, display=False):
    if display and cell.get("displayValue") is not None:
        return cell["displayValue"]
    obj = cell.get("objectValue")
    if isinstance(obj, dict) and "values" in obj:
        return ", ".join(str(v.get("email") or v.get("name")) if isinstance(v, dict) else str(v) for v in obj["values"])
    return cell["value"] if cell.get("value") is not None else cell.get("displayValue")


def records(sheet, display=False):
    titles = {c["id"]: c["title"] for c in sheet["columns"]}
    for row in sheet["rows"]:
        cells = {titles[c["columnId"]]: cell_value(c, display) for c in row["cells"] if c["columnId"] in titles}
        yield {t: cells.get(t) for t in titles.values()}


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def formula_like(sheet, display=False):
    """How many text values a spreadsheet app could run as a formula."""
    values = [c["title"] for c in sheet["columns"]] + [v for rec in records(sheet, display) for v in rec.values()]
    return sum(isinstance(v, str) and v.startswith(FORMULA_START) for v in values)


def csv_text(value, excel_safe=False):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if excel_safe and isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return str(value)


def write_csv(f, sheet, display=False, excel_safe=False):
    out = csv.writer(f, lineterminator="\n")
    out.writerow([csv_text(c["title"], excel_safe) for c in sheet["columns"]])
    n = 0
    for n, rec in enumerate(records(sheet, display), 1):
        out.writerow([csv_text(v, excel_safe) for v in rec.values()])
    return n
