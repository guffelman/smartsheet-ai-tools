---
name: smartsheet-maintain
description: Use when a Smartsheet or Bridge tool in this repo fails or returns something unexpected, when endpoint notes are stale, or when a needed Smartsheet task has no tool yet.
---

# Repairing and extending the Smartsheet tools

The public API is versioned and rarely breaks. The web app and Bridge endpoints are private and can change without notice.

## 1. Find what broke

    ./smartsheet doctor --sheet "<a test sheet>"

| Symptom | Likely cause | Do this |
|---|---|---|
| `SS_TOKEN is not set`, HTTP 401 | Missing or expired token, or wrong `SS_REGION` | Ask the person which. Not a code problem. |
| `no signed-in ... tab` | Signed out, or wrong browser session | Ask the person to sign in. Check `SS_BROWSER_SESSION` and `SS_REGION`. |
| `no open browser session` | Nothing open yet | Ask the person to run the command it shows and sign in |
| `errorCode -2` | Session key missing or renamed | Check where the page keeps it (`window.clientState`) |
| `errorCode -14` | Version missing or renamed | Same, for `clientState.version` |
| `errorCode 502`, HTTP 500 | Request body changed | Capture it again, section 2 |
| HTTP 400, code 40005 | A required header is missing | Compare header names with the web app's own request, section 2 |
| HTTP 404 or 501 on a private route | Endpoint moved or removed | Check the public API first, then capture again |
| `no longer returns ...`, `KeyError` | Reply changed | Capture it again, then fix the reader |
| `reads back differently` | Saved, but not as sent | Open the rule in Smartsheet, compare, fix the builder |
| `Refused` | A guard did its job | Not a bug. Ask the person. |
| `endpoint notes` check fails | Not verified in 90 days | Verify each listed page, then update its date |

Reproduce the failure before changing code. If you can't find the cause, say what you traced and stop. Do not add a
retry, a fallback or a skipped check to hide it.

## 2. Capture the current request

Only in a test workspace, never on a live sheet.

**Automation rules, the quick way:** have the person build the rule once in Smartsheet's own editor, then read it:

    ./smartsheet automation list "<test sheet>" --json

That shows the exact trigger, condition and action codes. The reply leaves out fields that were zero, false, empty
or an email address, so confirm those against the request.

**Anything else:**

1. Open the page in the signed-in browser and note what is already in `agent-browser network requests`.
2. Do the action once in the web app.
3. Find the new request. Note the method, path, query, header names and body fields.
4. Replay it through the tool on a test object with different values, to learn which fields matter.
5. Read the result back in Smartsheet. A success reply does not prove it saved what you meant.

Never write header values, cookies or real contents to a file. Use IDs like `1000000000001` and `person@example.com` in examples.

## 3. Update the tool

1. Add or change a test so it fails for the reason you found. `cli/test_cli.py` has a fake Smartsheet to extend.
2. Fix the one place that owns the behavior:

| What changed | File |
|---|---|
| Web app session, version or routes | `web-api/ss_web.py` |
| Trigger, condition or action codes | `cli/automation.py` |
| Row filters and changes | `cli/rowedit.py` |
| Public API calls and write rules | `public-api/ss_api.py` |
| CSV types and conversion | `cli/tabular.py` |
| Commands, menu and output | `cli/main.py`, `cli/ui.py` |
| Bridge modules and field types | `bridge-builder/`: run `index`, then `npm run catalog` |
| Bridge requests | `bridge-builder/src/client.js`, `bridge-status/src/bridge.js`, `bridge-status/bridge-api` |

3. Search for other users of the same endpoint or field and fix those too.
4. Run every test in the README, then try it on a test sheet.
5. Update the page in `docs/private-api/`, its "Last verified" date, and `coverage.md`. Only change a date after
   really checking that endpoint.

After rebuilding the Bridge catalog, read the diff. It should hold module and field names only. Remove anything
private to the tenant before committing.

## 4. Build a new tool

Pick the first option that works:

1. An existing command or a new flag on one.
2. The public API: check <https://developers.smartsheet.com/>.
3. A private endpoint, after a capture as in section 2.

Tell the person when only a private endpoint will do, because it can break. Agree on what the command does before building it.

Every tool that writes must:

- go through `Client.write` or `Client.authorize_sheet`, or a `WebApp` method that checks its allowlist **before** the request
- check that an ID belongs to the allowed sheet or workspace, not only that the caller says so
- have `--dry-run`, and back up whatever it replaces or deletes
- read the result back and fail if it differs
- never retry a write that may already have been saved

To add a command:

1. Put logic with no network calls in its own function, with a test.
2. Add the request method to `ss_api.py` or `ss_web.py`, with a test that a target outside the allowlist makes no request.
3. Add the command in `cli/main.py` with `add(...)`, which gives it `--json`. Use `dry=True` for writes.
4. Add a `MENU` entry if people will use it by hand.
5. Document it in `README.md` and `.claude/skills/smartsheet/SKILL.md`.
6. If it uses a private endpoint, write its page from `docs/private-api/endpoint-template.md` and add a field check to `doctor`.

To add an automation trigger or action, capture one real example, add it to `_trigger`, `_condition` or `_action` in
`cli/automation.py`, add its label to `TRIGGERS` or `ACTIONS`, and test it against the captured shape. Never fill in
a code by pattern: an unknown trigger type once saved as "run once on 01/01/1970" with no error.

## Before committing

- All tests pass, and the new one failed before the change.
- `git diff` holds no real names, emails, IDs, hostnames or tokens.
- Guards are no looser than before. Loosening one is the person's decision.
