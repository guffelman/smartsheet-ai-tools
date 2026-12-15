# Create or replace a workflow

Saves one automation workflow on a sheet. With `id` null it creates; with `id` set it replaces
that workflow entirely.

| | |
|---|---|
| Kind | write |
| Safe to repeat | no. A repeat with `id` null creates a second workflow with the same name. |
| Public API equivalent | none |
| Last verified | 2026-11-24 |

## Request

```
POST /b/home?formName=webop&formAction=SaveWorkflow&to=68000&ss_v=<version>
```

### Headers

| Name | Required | Description |
|---|---|---|
| `Content-Type` | yes | `application/json` |
| `x-smar-xsrf` | yes | Session key, see the README |

### Body

| Field | Type | Required | Description |
|---|---|---|---|
| `workflow` | object | yes | The workflow, see `objects/workflow.md` |
| `workflow.id` | integer or null | yes | null to create, the workflow's `id` to replace |
| `workflow.sheetID` | integer | yes | Web app sheet ID |
| `workflow.name` | string | yes | Shown in the workflow manager. Not unique. |
| `workflow.enabled` | boolean | yes | false saves it inactive |
| `workflow.frequency` | integer | yes | 1 = run when triggered |
| `workflow.optOutList` | array | yes | Send `[]` |
| `workflow.sheetColumns` | array | yes | Every column the workflow refers to: `{columnID, gridColumnDataType}`. Duplicates are accepted. |
| `workflow.rootNode` | object | yes | Trigger and the tree of conditions and actions |

## Response

`data` is empty on success. The new workflow's ID is not returned; list the sheet's workflows to
get it.

## Errors

| Status | Code | Meaning |
|---|---|---|
| 200 | 502 | Validation failed, for example a recipient `email` that is not an address |
| 500 | none | The body could not be processed, for example an alert recipient with `id` and `type` but no `email` |

## Example

An alert to one person when Tracking Number changes and Status is Approved.

```json
{"workflow": {"id": null, "sheetID": 1000000000001, "name": "Approved", "enabled": true,
  "frequency": 1, "optOutList": [],
  "sheetColumns": [{"columnID": 2000000000044, "gridColumnDataType": 9},
                   {"columnID": 2000000000009, "gridColumnDataType": 9}],
  "rootNode": {"type": "DmRootNode", "id": null,
    "trigger": {"type": "DmRowChangeTrigger_v1", "added": false, "changed": true, "deleted": false,
      "changeCriteriaList": [{"columnID": 2000000000044, "type": "DmCellChangeCriteria_v1"}],
      "columnId": 0, "daysAfter": 0, "triggerTimestamp": 0},
    "childNode": {"type": "DmIfElseNode", "id": null, "conditionNodes": [{
      "type": "DmConditionNode", "id": null, "logicalOperator": 0,
      "conditions": [{"columnID": 2000000000009, "operator": 119, "type": "oneValue_v1",
                      "values": [{"displayValue": "Approved"}]}],
      "childNode": {"type": "DmGeneralActionNode", "id": null, "action": {
        "type": "DmEmailRecipient_v1",
        "notificationCustomizationJson": "{\"version\":\"1\",\"fromCustomization\":{\"fromType\":\"AUTOMATION\"}}",
        "notificationCustomizationJsonSanitized": "{\"version\":\"1\",\"fromCustomization\":{\"fromType\":\"AUTOMATION\"}}",
        "includeAttachments": true, "includeComments": true, "includeMessageOnly": false,
        "readOnlyRecipients": false,
        "recipients": [{"id": 60000001, "email": "person@example.com", "type": 2}]}}}]}}}}
```

```json
{"serverStatus": true, "serverStatusText": "success", "errorCode": 0, "isLicensingError": false,
 "data": {}, "errors": []}
```

## Notes

- A success reply does not prove the workflow does what was intended. An unknown-but-accepted
  trigger type saved as a run-once trigger dated 01/01/1970. Read the workflow manager's own
  description after trying a new shape.
- Replacing by `id` keeps the workflow's `publicID`.
- Alerts go to real people as soon as the workflow is enabled and its trigger fires.
