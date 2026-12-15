"""Pull Smartsheet cell history for chosen columns on a sample of rows.

usage: SS_TOKEN=... python3 cell_history.py <sheet.json> <sheetId> <out.jsonl> <from> <to> <maxRows> <col>[,<col>...]
Resumable: skips (row, column) pairs already in out.jsonl.
"""
import json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

from ss_api import api_base

src, sheet_id, out, start, end, max_rows, cols = sys.argv[1:8]
cols = cols.split(",")
s = json.load(open(src))
cid = {c["title"]: c["id"] for c in s["columns"]}
rows = [r for r in s["rows"] if start <= r["createdAt"][:10] <= end]
rows.sort(key=lambda r: r["createdAt"])
step = max(1, len(rows) // int(max_rows))
rows = rows[::step][: int(max_rows)]

done = set()
if os.path.exists(out):
    for line in open(out):
        d = json.loads(line)
        done.add((d["rowId"], d["column"]))
jobs = [(r["id"], r["createdAt"], c) for r in rows for c in cols if (r["id"], c) not in done]
print(f"{len(rows)} rows, {len(jobs)} calls to make", flush=True)

tok = os.environ["SS_TOKEN"]
base = api_base()


def fetch(job):
    rid, created, col = job
    url = f"{base}/sheets/{sheet_id}/rows/{rid}/columns/{cid[col]}/history?includeAll=true"
    for attempt in range(8):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.load(resp).get("data", [])
            hist = [{"at": h.get("modifiedAt"), "by": (h.get("modifiedBy") or {}).get("email"), "value": h.get("value")} for h in data]
            return {"rowId": rid, "created": created, "column": col, "history": hist}
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(20 * (attempt + 1))
                continue
            return {"rowId": rid, "created": created, "column": col, "error": e.code}
    return {"rowId": rid, "created": created, "column": col, "error": "rate-limited"}


t0 = time.time()
with open(out, "a") as f, ThreadPoolExecutor(4) as pool:
    for i, rec in enumerate(pool.map(fetch, jobs), 1):
        f.write(json.dumps(rec) + "\n")
        f.flush()
        if i % 25 == 0:
            print(f"{i}/{len(jobs)} in {time.time() - t0:.0f}s", flush=True)
print("done", flush=True)
