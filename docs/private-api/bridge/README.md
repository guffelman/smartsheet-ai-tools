# Bridge API

Bridge by Smartsheet has no published API. Its web app talks to a JSON API on the tenant's own
host, and the same calls work with an API key. This page covers what is known to work on one
tenant. `bridge-builder/` is the client that uses it.

Last verified 2026-11-24.

## Host

```
https://<tenant>.bridge.smartsheet.com
```

## Authentication

| Header | Required | Description |
|---|---|---|
| `x-converse-token` | yes | A Bridge API key, or the signed-in web session's token. Never write the value into a file, log or document. |
| `x-converse-space` | on workspace-scoped calls | The workspace UUID the call applies to |
| `Content-Type` | with a body | `application/json` |

The tools in this repo read the key from `BRIDGE_KEY`. The web app sends the same two headers with its session
token, so a call captured from the web app can be replayed with the key.

## Conventions

- Workspaces, workflows and other objects are identified by `objectUUID`.
- List calls are `POST /api/query/<type>?pagination=1` with a filter body:

```json
{"filters": [{"field": "state", "condition": "IS_EQUAL_TO", "value": ["ACTIVE"]}],
 "fromRecord": 0, "maxRecords": 200}
```

  The reply is `{"data": [...]}`. Page with `fromRecord` until fewer than `maxRecords` come back.
- Errors return a non-2xx status with `errorMsg` in the body. A workflow that does not exist has
  returned both 404 and 500.
- A workflow is called a conversation in the API. Its name is `intent`.

## Endpoints

| Call | Page |
|---|---|
| List workspaces, create a workspace | `workspaces.md` |
| List, get, create and replace workflows | `workflows.md` |

## Safety

- Every workspace except a named sandbox is production. `bridge-builder` refuses a write to any
  workspace not listed in `sandboxWorkspaces`, snapshots a workflow before replacing it, and logs
  every request.
- A pulled workflow can contain stored account secrets inside HTTP-call steps. Keep pulled
  production flows out of git and out of documents.

## Not captured

- Connecting an integration (for example Smartsheet sign-in) in a workspace
- Registering a trigger (sheet, event, workflow)
- Run logs, renaming or deleting a workspace, deleting a workflow
