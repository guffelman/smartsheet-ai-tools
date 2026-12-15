# Workflows

A workflow is a conversation record: a name (`intent`), a start state and a map of states
(`transits`). `bridge-builder/` converts these to and from readable YAML; see its README
for the state format.

All calls here need `x-converse-token` and `x-converse-space` set to the workflow's workspace.
Last verified 2026-11-24, in use by `bridge-builder`.

## List workflows

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |

```
POST /api/query/basectx?pagination=1
```

| Field | Type | Required | Description |
|---|---|---|---|
| `fromRecord` | integer | yes | Offset, from 0 |
| `maxRecords` | integer | yes | Page size; 200 works |

`data` is an array of full workflow records. `bridge-builder` filters the reply on `workspace`
equal to the UUID it asked for, so do the same.

## Get a workflow

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |

```
GET /api/conversation/{name}
```

`{name}` is the workflow's `intent`, URL-encoded. Returns the record:

| Field | Type | Description |
|---|---|---|
| `objectUUID` | string | Workflow UUID |
| `intent` | string | Workflow name |
| `workspace` | string | Workspace UUID. Check it matches the one you meant before writing. |
| `startState` | string | Name of the first state |
| `transits` | object | State name to state definition |

A workflow that does not exist returns 404 or 500.

## Create a workflow

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. Get by name first; a second create has not been tested. |

```
POST /api/conversation/
```

| Field | Type | Required | Description |
|---|---|---|---|
| `intent` | string | yes | Workflow name |
| `workspace` | string | yes | Workspace UUID, same as `x-converse-space` |
| `startState` | string | yes | Name of the first state |
| `transits` | object | yes | The states |

## Replace a workflow

| | |
|---|---|
| Kind | write |
| Safe to repeat | yes, with the same record |

```
PUT /api/conversation/{objectUUID}
```

Send the whole record as returned by Get, with `startState` and `transits` changed. Save the
record you got first: this call overwrites the workflow. `bridge-builder` writes that copy to
`snapshots/` before every replace.

## Example

Creating a workflow. The states are abbreviated; `bridge-builder build <file>` prints a full
compiled record.

```json
{"intent": "Demo", "workspace": "00000000-0000-0000-0000-000000000001", "startState": "GetRow",
 "transits": {"GetRow": {}}}
```

## Notes

- Saving a workflow does not make it run. A trigger has to be registered in the workspace's
  integration settings, which is not captured yet.
- Module names are scoped by plugin. `update_row` exists under two plugins on the tenant tested, so a
  state has to name the plugin explicitly.
