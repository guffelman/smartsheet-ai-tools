---
name: smartsheet
description: Use when asked to list, read, create, import, export, update or automate Smartsheet sheets or rows, or to build a Bridge by Smartsheet workflow, from the command line.
---

# Using the Smartsheet tools

Run `./smartsheet` from the repo root. Add `--json` to any command for output you can parse. Results go to
stdout, messages to stderr, and a failure exits non-zero. Do not run it with no arguments: that opens a menu for people.

## Before you start

1. `./smartsheet doctor`. The browser check only matters for automations.
2. If it says `SS_TOKEN` is missing, ask the person to set it. Do not ask them to paste it into chat.
3. An account outside the US needs `SS_REGION` set to `eu`, `au` or `gov`. A valid token that is refused can mean the region is wrong.
4. The first write needs `./smartsheet setup`, which creates a sandbox workspace. Ask before running it.

## Choose a command

| Goal | Command |
|---|---|
| Find a sheet | `smartsheet list --search "tracker" --json` |
| See columns and types | `smartsheet show "Tracker" --json` |
| CSV into a new sheet | `smartsheet import data.csv --name "Tracker" --dry-run` |
| CSV into an existing sheet | `smartsheet import data.csv --sheet "Tracker" --dry-run` |
| Read rows, with their IDs | `smartsheet rows list "Tracker" --where "Status=Open" --json` |
| Change rows | `smartsheet rows update "Tracker" --where "Status=Open" --set "Status=Done" --dry-run` |
| Delete rows | `smartsheet rows delete "Tracker" --where "Status=Cancelled" --dry-run` |
| Sheet to CSV or JSON | `smartsheet export "Tracker" -o tracker.csv` |
| List automations | `smartsheet automation list "Tracker"` |
| Add an automation | `smartsheet automation add "Tracker" --name "..." --when ... --dry-run` |
| Delete an automation | `smartsheet automation delete "Tracker" <id> --dry-run` |
| Bridge workflow | `bridge-builder/README.md` |
| Collections, forms | `web-api/ss_web.py` |

Use an automation for a rule on one sheet: alerts, date stamps, assigning. Use Bridge for several steps, several
sheets, or calls to another system.

## Writes

1. Run with `--dry-run`. Show the person the target, row count and column types, or the rule.
2. Run it without `--dry-run` once they agree.
3. Report what the command verified.

A sheet or workspace that is not allowed is refused. `smartsheet allow` and any write to a live target need a person
to type the name at a terminal. Give them the exact command to run. Never work around it.

If an import stops partway, do not run it again from the start: that duplicates rows. Check the end of the sheet,
then continue with the `--sheet` and `--skip-rows` values in the error.

## Row details

- `--where` takes `Status=Done`, `Status!=Done`, `Owner is blank`, `Owner is not blank`, `Done is checked`. Repeat it for "and".
  Upper and lower case match each other. Use `--id` for exact rows.
- The dry run prints a code to pass as `--expect` (`expect` in the JSON). It stands for those exact rows, what they hold
  and the change. Show the person the rows first. If it is refused, something changed: show them a new dry run.
- A date can be `2026-01-31` or, with `--dates` when the order is unclear, `01/31/2026`. Checkboxes use `is checked`.
- `--set "Owner="` clears a cell. Cells holding a formula or a cell link are refused.
- Deleting a row deletes its child rows. They are in the preview and the count.
- The backup can't restore attachments or comments on a deleted row.
- To add rows, import a CSV with `--sheet`.

## Import details

- Types are guessed only when every value in a column agrees. Override with `--type "Status=PICKLIST"`.
- The first column becomes the primary column and is always text.
- A date like 01/02/2026 is ambiguous and stays text unless you pass `--dates mdy` or `--dates dmy`. Ask which it is.
- Values with leading zeros stay text, and so does the rest of their column.
- Matching is by exact column title. Formula and system columns can't be imported.

## Automation details

| Flag | Values |
|---|---|
| `--when` | `added`, `changed`, `added-or-changed`, `changed:Status`, `changed:Status=Done`, `date:Due Date@8`, `weekly:mon@8` |
| `--if` (repeat for "and") | `Status=Done`, `Status!=Done`, `Owner is blank`, `Owner is not blank`, `Done is checked`, `Modified not in last 14 days` |
| One action | `--alert Owner`, `--record-date "Closed On"`, `--assign "Owner=person@example.com"` |

    ./smartsheet automation add "Tracker" --name "Overdue" --when "date:Due Date@8" --if "Status!=Done" \
        --alert Owner --subject "Due today: {{Task}}" --dry-run

- Alerts reach real people as soon as the rule is on. Offer `--off` so the person can check it first.
- Alerting or assigning a specific person needs `--contact email=id`. The ID only appears on a rule that already
  uses that person: look in `automation list --json`. Do not guess which ID belongs to whom.
- Hours follow Smartsheet's time zone setting, which the tool does not show.
- Not supported yet: other weekdays, move or copy row, approvals, update requests, "or" conditions. Say so, or
  follow `.claude/skills/smartsheet-maintain/SKILL.md` to add one. Do not guess a code.
- An edit made seconds after a row is added does not fire a "changed" rule.

Automations need a browser tab signed in to Smartsheet (`app.smartsheet.com`, or the region's own address) that `agent-browser` can reach. Set
`SS_BROWSER_SESSION` if it is not the `default` session. Signing in is the person's job.
