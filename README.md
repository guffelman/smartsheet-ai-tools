# Smartsheet AI Tools / Command Line Utilities

Command line tools for Smartsheet and Bridge by Smartsheet, built so a person or a coding agent can
read widely and write only where allowed. Includes reference notes for endpoints the public API
does not cover.

## Quick start

    export SS_TOKEN=...        # Smartsheet > Personal Settings > API Access
    ./smartsheet               # guided menu
    ./smartsheet setup         # create a sandbox workspace, needed before the first write

    ./smartsheet import parts.csv --dry-run          # preview the columns and types
    ./smartsheet import parts.csv                    # new sheet in the sandbox
    ./smartsheet import more.csv --sheet "parts"     # add rows
    ./smartsheet export "parts" -o parts.csv         # or .json
    ./smartsheet rows list "parts" --where "Status=Open"
    ./smartsheet rows update "parts" --where "Status=Open" --set "Status=Done" --dry-run
    ./smartsheet automation add "parts" --name "Done" --when "changed:Status=Done" --alert Owner --dry-run
    ./smartsheet doctor                              # check access and stale endpoint notes

The command needs Python 3.9+ and nothing else. Automations also need
[`agent-browser`](https://github.com/vercel-labs/agent-browser) and a tab signed in to Smartsheet, because the public API
cannot create them. To run it from anywhere: `ln -s "$PWD/smartsheet" ~/.local/bin/smartsheet`.

Accounts outside the US need `SS_REGION` set to `eu`, `au` or `gov`. The Bridge tools only accept
`*.bridge.smartsheet.com` hosts.

Settings, write logs and backups go in `~/.smartsheet-tools`, or `SS_HOME`. Backups hold sheet contents.

## For AI agents

Clone the repo, set `SS_TOKEN`, and open your agent in the folder. Claude Code loads `CLAUDE.md` and the skills by itself.
With any other agent, tell it to read `AGENTS.md` first. Then ask for what you want, such as "list the open rows on my Tracker sheet".

[`AGENTS.md`](AGENTS.md) points to two sets of instructions: [using the tools](.claude/skills/smartsheet/SKILL.md), and
[repairing them or building new ones](.claude/skills/smartsheet-maintain/SKILL.md).

## What's here

| Folder | What it does | Needs |
|---|---|---|
| [`smartsheet`](smartsheet), [`cli/`](cli/) | Rows, CSV import, export and sheet automations from one command | Python 3.9+, Smartsheet API token |
| [`bridge-builder/`](bridge-builder/) | Pull Bridge workflows into YAML, validate, diff, and push them to a sandbox workspace | Node 22+, Bridge API key |
| [`bridge-status/`](bridge-status/) | Dashboard and alerts for failing Bridge workflows, plus `bridge-api`, a read-only shell client | Node 24, Bridge API key |
| [`public-api/`](public-api/) | Python client for the public API with guarded writes, and a cell history export | Python 3.9+, Smartsheet API token |
| [`web-api/`](web-api/) | Automation rules, forms and collections through the web app's own endpoints | Python 3.9+, `agent-browser`, a signed-in tab |
| [`docs/private-api/`](docs/private-api/) | Reference notes for the web app and Bridge endpoints | |

## Credentials

Every tool reads credentials from the environment. None of them stores one.

| Variable | Used by |
|---|---|
| `BRIDGE_HOST` | Bridge tools, for example `your-tenant.bridge.smartsheet.com` |
| `BRIDGE_KEY` | Bridge tools |
| `SS_TOKEN` | `smartsheet`, `public-api/` |
| `SS_REGION` | `smartsheet`, `public-api/`, `web-api/`: `us` (default), `eu`, `au` or `gov` |

`web-api/` uses no token. Its calls run inside a browser tab you have already signed in to.

## Write safety

- `bridge-builder` saves only to workspaces in `sandboxWorkspaces` and snapshots a workflow before replacing it.
- `bridge-status` and `bridge-api` only read.
- `public-api` refuses a write to anything not listed in `targets.json`. A live target also needs its name typed at the terminal.
- `smartsheet rows` changes or deletes rows only with the `--expect` code from a dry run, and only while those rows are unchanged.
- `web-api` refuses a write to any sheet, workspace or asset not passed in its allowlists.

Pulled workflows can contain credentials from HTTP-call steps. The folders they land in are ignored by git.

## Tests

    cd bridge-builder && npm ci && npm test
    cd bridge-status && npm test
    python3 -m unittest discover -s cli
    python3 -m unittest discover -s public-api
    python3 -m unittest discover -s web-api

## Status

Unofficial, and not affiliated with Smartsheet. The private endpoints are undocumented and can
change without notice. Check Smartsheet's terms for your account before using them. For the
supported API, see [developers.smartsheet.com](https://developers.smartsheet.com/).

[MIT license](LICENSE).
