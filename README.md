# Smartsheet AI Tools / Command Line Utilities

Command line tools for Smartsheet and Bridge by Smartsheet, built so a person or a coding agent can
read widely and write only where allowed. Includes reference notes for endpoints the public API
does not cover.

| Folder | What it does | Needs |
|---|---|---|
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
| `SS_TOKEN` | `public-api/` |

`web-api/` uses no token. Its calls run inside a browser tab you have already signed in to.

## Write safety

- `bridge-builder` saves only to workspaces in `sandboxWorkspaces` and snapshots a workflow before replacing it.
- `bridge-status` and `bridge-api` only read.
- `public-api` refuses a write to anything not listed in `targets.json`. A live target also needs its name typed at the terminal.
- `web-api` refuses a write to any sheet, workspace or asset not passed in its allowlists.

Pulled workflows can contain credentials from HTTP-call steps. The folders they land in are ignored by git.

## Tests

    cd bridge-builder && npm ci && npm test
    cd bridge-status && npm test
    python3 -m unittest discover -s public-api
    python3 -m unittest discover -s web-api

## Status

Unofficial, and not affiliated with Smartsheet. The private endpoints are undocumented and can
change without notice. Check Smartsheet's terms for your account before using them. For the
supported API, see [developers.smartsheet.com](https://developers.smartsheet.com/).
