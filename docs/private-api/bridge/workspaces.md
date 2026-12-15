# Workspaces

## List workspaces

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |
| Last verified | 2026-11-24, in regular use by `bridge-builder workspaces` |

```
POST /api/query/workspace?pagination=1
```

Headers: `x-converse-token`. `bridge-builder` sends no `x-converse-space` on this call.

### Body

| Field | Type | Required | Description |
|---|---|---|---|
| `filters` | array | yes | `[{"field": "state", "condition": "IS_EQUAL_TO", "value": ["ACTIVE"]}]` for live workspaces |
| `maxRecords` | integer | no | `bridge-builder` sends 500 |

### Response

`data` is an array of workspace records:

| Field | Type | Description |
|---|---|---|
| `objectUUID` | string | The workspace UUID, used as `x-converse-space` |
| `name` | string | Workspace name |
| `state` | string | `ACTIVE` |
| `serviceOwner` | string | UUID of the tenant's owning service |
| `createTime`, `lastUpdateTime` | integer | Nanoseconds since the epoch. Also sent as `...String`. |
| `keys`, `orderBy`, `delete` | | Present on every record; not examined |

### Example

```json
{"data": [{"objectUUID": "00000000-0000-0000-0000-000000000001", "name": "Testing",
           "state": "ACTIVE", "createTime": 1700000000000000000}]}
```

## Create a workspace

| | |
|---|---|
| Kind | write |
| Safe to repeat | not tested. Check the list first; whether names must be unique is unknown. |
| Last verified | 2026-11-24, captured from the Bridge web app (Manage Workspaces, New Workspace) |

```
POST /api/workspace
```

Headers: `x-converse-token`, `x-converse-space` (the web app sent the workspace that was
current at the time), `Content-Type`.

### Body

| Field | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes | The new workspace's name |

### Response

HTTP 200. The reply body was not recorded. List workspaces afterwards to get the new
`objectUUID`.

### Example

```json
{"name": "TEST_WORKSPACE"}
```

### Notes

- A new workspace has no connected integrations. Smartsheet has to be signed in again inside it
  before a workflow there can read or write a sheet, and each trigger is registered per
  workspace.
- This call has only been made through the web app. It has not been replayed with the API key.
