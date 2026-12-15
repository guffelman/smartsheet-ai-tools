# How to call private Smartsheet APIs

The public REST API (`https://api.smartsheet.com/2.0`) cannot create several things the web app
can: forms, automation rules, filters, conditional formatting, dashboards, collections, WorkApps,
Data Shuttle workflows and DataTable connections. The web app creates them by calling its own
endpoints. This folder documents those endpoints so they can be called directly.

These endpoints are unsupported. Smartsheet can change or remove them without notice, so every
entry carries the date it was last verified.

## Contents

| File | What |
|---|---|
| `coverage.md` | What the public API covers, what it does not, and which private endpoints are documented |
| `endpoints/` | One reference page per endpoint |
| `objects/workflow.md` | The automation workflow object: triggers, conditions, actions, codes |
| `bridge/` | The Bridge API on the tenant's Bridge host: authentication, workspaces, workflows |
| `endpoint-template.md` | The page layout every endpoint reference follows |

## Use the public API first

If `coverage.md` lists a public endpoint, use it. It is versioned, token-authenticated and
supported. A private endpoint is only for a gap in the public API.

## Authentication

Private endpoints accept the signed-in web session, not an API token. Calls are made from a
browser tab that is already signed in to `app.smartsheet.com`, so the session never leaves the
browser. `web-api/ss_web.py` does this through `agent-browser eval`.

Every call needs two things, both supplied by the page:

| What | Where it comes from |
|---|---|
| Session cookie | Sent by the browser automatically on a same-origin `fetch` |
| `x-smar-xsrf` header | The value of `window.clientState.sessionKey` in the signed-in page |

A call without the header, or with a wrong value, returns HTTP 200 with `errorCode: -2`.

- Never copy the cookie or the session key into a script, file, log or document. Read the key
  inside the page and use it there.
- Reference pages name the headers a call needs. They never contain header values.
- The session has the full access of the signed-in user. Scope every write with an explicit
  allowlist of sheet IDs, the same way public API writes are scoped. `ss_web.WebApp` refuses a
  write to a sheet that is not in `allowed_sheets`.

## Conventions

There are two endpoint families on `https://app.smartsheet.com`. These notes were only checked there. With `SS_REGION` set,
the tools use `app.smartsheet.eu`, `app.smartsheet.au` or `app.smartsheetgov.com` instead.

**Form actions** (`POST /b/home`). Used by the grid, automation and most older features.

```
POST /b/home?formName=webop&formAction=<Action>&to=68000&ss_v=<version>
Content-Type: application/json
x-smar-xsrf: <session key>
```

- `ss_v` is the web app version, `window.clientState.version` (for example `555.0.0`). Leaving
  it out returns `errorCode: -14`.
- The body is JSON for the actions documented here. Older actions (for example `pollServer`)
  send a form body with `sk`, `parm1` to `parm4` instead; none of those are documented yet.
- Every reply is HTTP 200 with this envelope. Check `errorCode`, not the status.

```json
{"serverStatus": true, "serverStatusText": "success", "errorCode": 0,
 "isLicensingError": false, "data": {}, "errors": []}
```

| errorCode | Meaning seen so far |
|---|---|
| 0 | Success |
| -2 | Missing or wrong `x-smar-xsrf` |
| -14 | Missing `ss_v` |
| 502 | Body failed validation (for example a recipient email that is not an address) |

A malformed body can also return HTTP 500 with an HTML error page and no envelope.

**REST** (`/2.0/...` on `app.smartsheet.com`, not `api.smartsheet.com`). Same header, plain JSON,
normal status codes. Send an `x-smar-trace-id` header too, any new UUID: since December 2026 some routes answer
`400 INVALID_REQUEST` (code 40005) without it. These are internal routes; only some match the public API.

**IDs.** The web app uses its own numeric IDs. They are not the public API IDs and cannot be
converted by arithmetic.

| Object | Web app ID comes from |
|---|---|
| Sheet | `GET /2.0/solutions/sheets/{permalinkToken}/ancestry` (see `endpoints/sheet-ancestry.md`). The web app calls the public ID the masked ID and its own the unmasked ID. |
| Column | `GET /2.0/grids/{sheetId}/columns` (see `endpoints/grid-columns.md`), with titles. `currentGridColumns` in `GetWorkflowsBySheet` gives the same IDs in grid order without titles. |
| Workflow | `id` in `GetWorkflowsBySheet`. `publicID` there is the public API rule ID. |
| Contact (alert recipient) | Only seen on a saved workflow so far. No lookup endpoint captured yet. |

## Adding an endpoint

1. In a test workspace, do the action once in the web app with network capture on (DevTools,
   or `agent-browser network requests` against the automation browser).
2. Find the request that made the change. Note method, URL, query, required headers and body.
3. Replay it through `ss_web.py` with different values against the test workspace to confirm
   which fields matter. Create the next object through the call, not through the window.
4. Read the result back in the web app itself. A call that returns success can still have saved
   something other than what you meant: a guessed trigger type once saved as "run once on
   01/01/1970" with no error.
5. Write the page from `endpoint-template.md`, with a redacted example. Add it to `coverage.md`.
6. Record the verified date. Re-verify before relying on a page older than 90 days.

## Safety

- Capture and test only in a test workspace. Never against a live sheet.
- Never open a sheet in the web app when opening it has side effects on its data.
- Redact every example: no real names, emails, sheet contents or IDs of live objects.
