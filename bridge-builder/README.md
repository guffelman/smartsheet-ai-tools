# bridge-builder

Pull Smartsheet Bridge workflows into readable YAML, edit or generate them (by hand or with AI),
validate them, and push them to a sandbox workspace. It never saves
to any other workspace.

    npm ci
    cp bridge-builder.config.example.json bridge-builder.config.json   # host and sandbox IDs
    export BRIDGE_KEY=...
    node src/cli.js <command>

| Command | What it does |
|---|---|
| `workspaces` | list workspaces, marking sandboxes |
| `index` | refresh `data/corpus` (every workflow, read-only) so child workflows resolve by name |
| `pull <workspace> [name...]` | write `flows/<workspace>/<workflow>.yaml` |
| `validate <file>... [--sandbox]` | broken step links, unknown states in `{{states...}}` references, missing child workflows, redacted values; `--sandbox` also checks sheets against `sandboxSheets` |
| `build <file>` | print the Bridge JSON a flow compiles to |
| `diff <file>` | compare a flow with the live version |
| `push <file>` | save to the flow's workspace, only if it is in `sandboxWorkspaces`; snapshots the old version and reads it back |
| `restore <snapshot>` | put a snapshot back (sandbox only) |

## Flow format

```yaml
workspace: <workspace uuid>
workflow: Demo
start: GetRow
states:
  GetRow:
    run:
      - get_row: { sheet: "{{runtime.sheetID}}", rowID: "{{runtime.event.id}}" }
    next: HasPart
  HasPart:
    junction:
      logictree_isempty: { entity: "{{states.GetRow.smartsheet.get_row.row.cells.Part.value}}" }
    paths: { success: Missing, failure: Done }
  Missing: { child: Child_Post, input: { Row: "{{states.GetRow.smartsheet.get_row.row}}" } }
  Done: {}
```

- Module fields are plain values. Their Bridge type comes from `src/catalog.json`, built from real
  workflows. Run `index` and then `npm run catalog` to rebuild it from your own tenant. Give an unusual type explicitly: `{ $t: STRING, $v: ... }`.
- A junction is one state with `junction` and `paths`; it compiles to Bridge's `$start`, `$main` and path states.
- `child` is a workflow name in the same workspace, or `{ workspace, name }`.
- A state that the compact form can't reproduce exactly is kept as `raw`.

## Safety

- A sheet given as a reference, such as `{{runtime.sheetID}}`, is only known when the workflow runs. `push` and
  `restore` warn about it but cannot check it.
- Reads go anywhere. Writes go only to `sandboxWorkspaces` in `bridge-builder.config.json`.
- Every write snapshots the current version to `snapshots/` and every request is logged to `.bridge-audit.log`.
- Pulled flows can contain credentials from HTTP-call steps; `flows/` stays out of git.

`npm test` runs the format, validator and client tests (the round-trip test uses the local corpus when present).
