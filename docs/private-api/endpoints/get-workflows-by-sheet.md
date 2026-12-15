# List a sheet's workflows

Returns every automation workflow on a sheet, in full, plus the sheet's columns in grid order.

| | |
|---|---|
| Kind | read |
| Safe to repeat | yes |
| Public API equivalent | `GET /sheets/{id}/automationrules`, which omits triggers, conditions and multi-action rules |
| Last verified | 2026-11-24 |

## Request

```
POST /b/home?formName=webop&formAction=GetWorkflowsBySheet&to=68000&ss_v=<version>
```

### Headers

| Name | Required | Description |
|---|---|---|
| `Content-Type` | yes | `application/json` |
| `x-smar-xsrf` | yes | Session key, see the README |

### Body

| Field | Type | Required | Description |
|---|---|---|---|
| `sheetId` | integer | yes | Web app sheet ID. Note the lower-case `d`; `SaveWorkflow` uses `sheetID`. |

## Response

`data` holds:

| Field | Type | Description |
|---|---|---|
| `workflows` | array | Workflow objects, see `objects/workflow.md`. Each adds `id`, `publicID`, `creatorUserID`, `status`, `userCanModify`, `insertDateTime`, `modifyDateTime`, `modifiedByUserID`, `modifiedByUserFullName`. |
| `currentGridColumns` | array | One entry per column, in grid order: `columnID`, `gridColumnDataType`, `gridColumnType`, `hasColumnFormula`. No titles. |

## Example

```json
{"sheetId": 1000000000001}
```

```json
{"serverStatus": true, "errorCode": 0, "data": {
  "workflows": [{"id": 340000001, "publicID": 4000000000000004, "sheetID": 1000000000001,
    "name": "Completed Date", "enabled": true, "frequency": 1,
    "rootNode": {"type": "DmRootNode", "id": 1,
      "trigger": {"type": "DmRowChangeTrigger_v1", "added": false, "changed": true, "deleted": false,
        "changeCriteriaList": [{"type": "DmCellChangeCriteria_v1", "columnID": 2000000000068}]},
      "childNode": {"type": "DmGeneralActionNode", "id": 2,
        "action": {"type": "DmRecordADate_v1", "columnConfigs": [{"columnId": 2000000000069}]}}}}],
  "currentGridColumns": [{"columnID": 2000000000000, "gridColumnDataType": 9, "gridColumnType": 0,
    "hasColumnFormula": false}]}}
```

## Notes

- `grid-columns.md` lists the same column IDs with their titles.
- The server drops fields that were sent as zero, false or empty, and returns whole numbers as
  floats (`14.0`). Normalize before comparing with what was sent.
