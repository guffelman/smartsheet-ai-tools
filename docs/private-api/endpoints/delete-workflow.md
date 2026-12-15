# Delete a workflow

Permanently deletes one automation workflow.

| | |
|---|---|
| Kind | write |
| Safe to repeat | not tested on an ID that is already gone |
| Public API equivalent | `DELETE /sheets/{id}/automationrules/{ruleId}`, which refuses multi-action and Record a date rules |
| Last verified | 2026-11-24 |

## Request

```
POST /b/home?formName=webop&formAction=DeleteWorkflow&to=68000&ss_v=<version>
```

### Headers

| Name | Required | Description |
|---|---|---|
| `Content-Type` | yes | `application/json` |
| `x-smar-xsrf` | yes | Session key, see the README |

### Body

| Field | Type | Required | Description |
|---|---|---|---|
| `workflowID` | integer | yes | The workflow's `id` from `GetWorkflowsBySheet` |

## Response

`data` is empty on success.

## Example

```json
{"workflowID": 340000001}
```

## Notes

- The body names no sheet. Before calling, confirm the ID belongs to a sheet you are allowed to
  change by listing that sheet's workflows. `ss_web.WebApp.delete_workflow` does this.
- Captured from the web app deleting a workflow. `ss_web.delete_workflow` has not been run yet.
