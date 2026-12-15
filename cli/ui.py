"""Terminal output. Results go to stdout, everything else to stderr."""
import os
import re
import sys

CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}


def clean(text):
    """Sheet content can hold terminal escape codes, so control characters never reach the screen."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str("" if text is None else text))


def is_terminal():
    return sys.stdout.isatty()


def paint(text, style, stream=None):
    stream = stream or sys.stdout
    if not stream.isatty() or os.environ.get("NO_COLOR"):
        return text
    return f"\033[{CODES[style]}m{text}\033[0m"


def note(text, style="dim"):
    print(paint(clean(text), style, sys.stderr), file=sys.stderr)


def ok(text):
    print(paint("✓ ", "green", sys.stderr) + clean(text), file=sys.stderr)


def fail(text):
    print(paint("✗ ", "red", sys.stderr) + clean(text), file=sys.stderr)


def table(headers, rows, limit=48):
    fit = lambda text: text if len(text) <= limit else text[:limit - 1] + "…"
    headers = [fit(clean(h)) for h in headers]
    rows = [[fit(clean(c)) for c in row] for row in rows]
    widths = [max([len(h)] + [len(r[i]) for r in rows]) for i, h in enumerate(headers)]
    line = lambda cells: "  ".join(c.ljust(w) for c, w in zip(cells, widths)).rstrip()
    print(paint(line(headers), "bold"))
    print(paint(line(["─" * w for w in widths]), "dim"))
    for row in rows:
        print(line(row))


def progress(done, total, label):
    if not sys.stderr.isatty():
        return
    filled = int(24 * done / total) if total else 24
    end = "\n" if done >= total else ""
    print(f"\r{label}  {'█' * filled}{'░' * (24 - filled)}  {done}/{total}", end=end, file=sys.stderr, flush=True)
