# Coverage

Checked against the public API reference on 2026-11-24.

| Object | Public API | Private endpoint |
|---|---|---|
| Sheets, columns, rows, summary fields | Full create, read, update, delete | Not needed |
| Row move and copy between sheets | `POST /sheets/{id}/rows/move`, `/rows/copy` | Not needed |
| Sheet copy | `POST /sheets/{id}/copy`; `include` takes attachments, cellLinks, data, discussions, filters, forms, ruleRecipients, rules, shares | Not needed |
| Reports | `POST /reports` (row and sheet summary reports), scope, columns, definition | Not needed |
| Automation rules | List, get, update, delete only, and only for single-action alerts, approval requests and update requests. No create. | Documented: `SaveWorkflow`, `GetWorkflowsBySheet`, `DeleteWorkflow` |
| Forms | None. Forms only travel with a sheet copy. | Documented: list, create, get (`endpoints/forms.md`). Settings change seen. Fields are not on these routes. |
| Sheet filters | None. Filters only travel with a sheet copy. | Read route seen (`GET /2.0/grids/{id}/savedFilters`). Create not captured. |
| Conditional formatting | Read-only row property | Not captured |
| Dashboards | Copy and move only. No create, no widgets. | Not captured |
| Collections | Not in the reference | Documented: create, get, add pages, add a link page, delete (`endpoints/collections.md`). Rename seen, body not examined. Permissions, removing a page and reordering not captured. |
| WorkApps | Not in the reference | Not captured |
| Data Shuttle workflows | Not in the reference | Not captured |
| DataTables and lookup connections | Not in the reference | Not captured |
| Bridge workflows | No published API | Documented: list, get, create, replace (`bridge/workflows.md`). `bridge-builder/` is the client. |
| Bridge workspaces | No published API | Documented: list and create (`bridge/workspaces.md`) |
| Bridge integration sign-in and triggers | Set per workspace in the Bridge web app (Integrations). | Not captured |

## Behavior learned from the public API

- A new sheet can answer 404 for a few seconds after `POST /workspaces/{id}/sheets`. Wait until
  a read succeeds before writing rows.
- A formula is stored with brackets dropped from one-word column names: `[Status]@row` comes
  back as `Status@row`.
- Rows cannot move between sheets when a system column in the source has the same name as a
  non-system column in the destination. With a system auto-number column on both sides, moved
  rows keep their numbers.
- A row move with `include=attachments,discussions` carries both. Formula column values arrive
  as static values when the destination column has no column formula.
- The public API refuses to read or delete a rule that is not a single-action notification,
  approval request or update request ("This rule is not accessible through the API"). A Record a
  date rule can only be removed with `DeleteWorkflow`.
- An edit made seconds after a row is added is folded into the add. A "when rows are changed"
  rule does not fire for it. An edit to a row that already exists fires within about a minute.
