# public-api

Both scripts use the Python standard library and read the token from `SS_TOKEN`.

## ss_api.py

Reads go anywhere. A write is refused unless its target is listed in `targets.json`.

    cp targets.example.json targets.json   # put your own IDs in it

```python
from ss_api import Client
c = Client()
c.get("/sheets/1000000000000001")
c.write("POST", "/sheets/1000000000000001/rows", [{"toBottom": True, "cells": []}], rows=1)
```

- `sandbox` targets are written without a prompt. `live` targets need their name typed at the terminal.
- A sheet is saved to `logs/backups/` before its first write. Those files hold sheet contents.
- `SS_HOME` sets the folder for `targets.json` and `logs/`. The default is the current folder.

## cell_history.py

Exports cell history for chosen columns on a sample of rows. It can resume after an interruption.

    python3 cell_history.py sheet.json <sheetId> out.jsonl 2026-01-01 2026-12-31 100 "Status,Due Date"

`sheet.json` is a saved `GET /sheets/{id}` reply. The output includes the email of whoever made each change.
