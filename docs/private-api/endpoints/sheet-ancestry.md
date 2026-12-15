# Get a sheet's workspace and web app ID

Returns the workspace that holds a sheet, with every sheet in it and each one's web app ID.

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |
| Public API equivalent | none that returns web app IDs |
| Last verified | 2026-11-24 |

## Request

```
GET /2.0/solutions/sheets/{permalinkToken}/ancestry
```

Host is `app.smartsheet.com`.

### Path parameters

| Name | Type | Description |
|---|---|---|
| `permalinkToken` | string | The last path segment of the sheet's permalink (`https://app.smartsheet.com/sheets/<token>`). The public API returns the permalink on `GET /sheets/{id}`. |

### Headers

| Name | Required | Description |
|---|---|---|
| `x-smar-xsrf` | yes | Session key, see the README |

## Response

| Field | Type | Description |
|---|---|---|
| `id` | integer | Web app workspace ID |
| `name` | string | Workspace name |
| `permalink` | string | Workspace permalink |
| `accessLevel` | string | The signed-in user's access, for example `OWNER` |
| `sheets` | array | Each sheet in the workspace: `id` (web app sheet ID), `name`, `permalink`, `createdAt`, `modifiedAt`, `accessLevel`, `permissions` |

## Example

```json
{"id": 80000001, "name": "TEST WORKSPACE", "accessLevel": "OWNER", "workspaceType": "SHARED",
 "sheets": [{"id": 1000000000001, "name": "Test Tracker",
             "permalink": "https://app.smartsheet.com/sheets/<token>", "accessLevel": "OWNER"}]}
```

## Notes

- Only the fields above were examined. The reply may also list reports and folders.
