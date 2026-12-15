# web-api

`ss_web.py` calls the Smartsheet web app's own endpoints from a signed-in browser tab, using
`agent-browser`. The session stays in the browser. See [`docs/private-api/`](../docs/private-api/).

```python
from ss_web import WebApp
app = WebApp("my-session", allowed_sheets=[1000000000001])
sheet = app.sheet_id("<permalink token>", "Test Tracker")
app.workflows(sheet)
```

A write to anything outside the allowlists raises `Refused` before a request is made.
