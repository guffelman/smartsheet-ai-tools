# List a sheet's columns with web app IDs

Returns each column's web app ID with its title, so nothing has to be matched by position.

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |
| Public API equivalent | `GET /sheets/{id}/columns`, which returns public IDs only |
| Last verified | 2026-12-15 |

## Request

```
GET /2.0/grids/{sheetId}/columns?includeDeserializedFormulas=true
```

Host is `app.smartsheet.com`. `sheetId` is the web app sheet ID. Needs `x-smar-xsrf` and `x-smar-trace-id` (any UUID).
Without the second it returns HTTP 400, code 40005.

## Response

| Field | Type | Description |
|---|---|---|
| `columns` | array | One per column |
| `columns[].id` | integer | Web app column ID, the one workflows use |
| `columns[].gridId` | integer | Web app sheet ID |
| `columns[].title` | string | Column title |
| `columns[].index` | integer | Position, from 0 |
| `columns[].dataType` | string | For example `TEXT` |
| `columns[].defaultType` | string | For example `TEXTNUMBER`, `SYS_UNIQUEID` |
| `columns[].hidden`, `locked`, `primary`, `validation` | boolean | Column settings |
| `columns[].format` | object | `format1`, `format2` (encoded) |

## Notes

- A sibling route, `GET /2.0/grids/{sheetId}/savedFilters`, returns `savedFilters` with
  `pagination`. It returned an empty list on a sheet with no filters. Creating a filter through
  this route is not captured yet.
