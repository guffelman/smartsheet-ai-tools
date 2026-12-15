# Workflow object

The object `SaveWorkflow` takes and `GetWorkflowsBySheet` returns. Everything here was captured
from the web app or confirmed by saving it and reading the workflow manager's description.
Last verified 2026-11-24.

```
workflow
  rootNode (DmRootNode)
    trigger
    childNode: DmGeneralActionNode  (an action, optionally followed by another in its childNode)
            or DmIfElseNode         (conditionNodes, each with conditions and a childNode)
```

Send `id: null` on every node when creating. The server assigns node IDs.

## Triggers

All triggers carry `added`, `changed`, `deleted`, `changeCriteriaList`, `columnId`, `daysAfter`,
`triggerTimestamp`. Send the unused ones as false, `[]` or 0.

| Web app label | `type` | Fields that matter |
|---|---|---|
| When rows are added | `DmRowChangeTrigger_v1` | `added: true` |
| When rows are changed | `DmRowChangeTrigger_v1` | `changed: true`, `changeCriteriaList` |
| When rows are added or changed | `DmRowChangeTrigger_v1` | `added: true`, `changed: true` |
| When a date is reached, Date field | `DmDateColumnTrigger_v1` | `columnId` (the date column), `hourOfDay` (0 to 23) |
| When a date is reached, custom recurrence | `DmDateRecurrenceTrigger_v1` | `hourOfDay`, `repeatEvery`, `repeatEveryFrequency`, `repeatOn`, `startsOn`, `triggerTimestamp` |
| When a date is reached, run once on a date | `DmDateTrigger_v1` | `triggerTimestamp`, `hourOfDay`. Not captured from the web app; inferred from a save that showed as "On 01/01/1970" with `triggerTimestamp: 0`. |

`changeCriteriaList` entries: `{"type": "DmCellChangeCriteria_v1", "columnID": <id>}` for any
value, plus `"values": [{"displayValue": "In Review", "numericValue": null}]` for a
specific value. Several entries mean any one of those changes. An empty list means any field.

Weekly on Monday at 8:00 AM:

```json
{"type": "DmDateRecurrenceTrigger_v1", "hourOfDay": 8, "repeatEvery": 1, "repeatEveryFrequency": 3,
 "repeatOn": {"frequency": 3, "daysOfWeek": [1]}, "startsOn": 1795478400000,
 "triggerTimestamp": 1795564800000}
```

`repeatEveryFrequency` 3 is weekly and `daysOfWeek` 1 is Monday. Other values are not captured.
`startsOn` is midnight UTC in milliseconds. The web app sent `triggerTimestamp` one day later.

## Conditions

A `DmConditionNode` holds `conditions` and `logicalOperator` (0 = and; "or" not captured).

```json
{"columnID": <id>, "operator": 119, "type": "oneValue_v1", "values": [{"displayValue": "Closed"}]}
```

`type` is `zeroValue_v1` when the operator takes no value, `oneValue_v1` when it takes one.
Numbers also send `numericValue`.

| operator | Web app label |
|---|---|
| 111 | is blank |
| 112 | is not blank |
| 117 | is checked |
| 119 | is one of |
| 120 | is not one of |
| 130 | is not in the last (days) |

A system Modified column accepts 130, so "not edited in 14 days" needs no helper column.

## Actions

| Web app label | `action.type` | Fields |
|---|---|---|
| Alert someone | `DmEmailRecipient_v1` | `recipients`, optional `subject` and `message` (use `{{Column Name}}` placeholders), `includeAttachments`, `includeComments`, `includeMessageOnly`, `readOnlyRecipients`, `notificationCustomizationJson` and its `Sanitized` twin |
| Record a date | `DmRecordADate_v1` | `columnConfigs: [{"columnId": <date column>}]` |
| Assign people | `DmAssignPeople_v1` | `columnConfigs: [{"columnId": <contact column>, "emailIds": [<contact id>], "emailAddresses": ["person@example.com"], "appendToMultiselect": false}]` |

Recipients:

| `type` | Meaning | Shape |
|---|---|---|
| 1 | Contacts in a cell | `{"id": <contact column ID>, "type": 1}` |
| 2 | A specific person | `{"id": <contact ID>, "email": "person@example.com", "type": 2}`. `email` is required on save and is not returned on read. |

`notificationCustomizationJson` for "Send from Smartsheet Automation":
`{"version":"1","fromCustomization":{"fromType":"AUTOMATION"}}` as a string.

A second action goes in the first action node's `childNode`.

## Not captured yet

- Other operators, "or" between conditions, the Otherwise branch
- Daily and monthly recurrence, end dates
- Change cell value, Clear cell value, Move rows, Copy rows, Lock rows, Request an update,
  Request an approval, Teams and Slack alerts
- Message includes specific fields, or message only
- How to look up a contact ID for a person who is on no saved workflow
