# bridge-status

Watches every Bridge workflow in every workspace, stores run history in SQLite, and can email when a
workflow starts failing.

    cp .env.example .env     # set BRIDGE_HOST
    export BRIDGE_KEY=...
    ./run                    # dashboard on http://localhost:8787
    ./run sweep-once         # one collection pass, no server

The dashboard has no sign-in and shows workflow names and error text. It listens on 127.0.0.1 unless
`BIND_HOST` says otherwise. The Docker image listens on every interface, so publish its port as
`-p 127.0.0.1:8787:8787` or put it behind a proxy that signs people in. To reach it under another name, add that name to
`ALLOWED_HOSTS`.

Email goes through Microsoft Graph: set `NOTIFIER=graph`, `ALERT_TO`, the `GRAPH_*` values in
`.env.example` and `GRAPH_CLIENT_SECRET`.

## Read-only

`src/bridge.js` reaches four query endpoints (`workspace`, `basectx`, `conversation`, `request`) and
one GET for the error detail of a single run. Paths are matched literally, request bodies may hold
only query fields, and the host must end in `.bridge.smartsheet.com`. Anything else throws before a
request is made.

`bridge-api` is the shell version with the same kind of checks. It logs each call to `.bridge-audit.log`.

    echo '{"maxRecords": 50}' | ./bridge-api query workspace
    BRIDGE_DRYRUN=1 ./bridge-api get /api/conversation/Demo

## Reading the board

A single failure does not say whether a workflow is dead or only failing on some rows, so each
failing row shows its consecutive failure streak over the last 20 runs.

A link to a workflow must carry its workspace, because names can repeat across workspaces:

    https://<tenant>.bridge.smartsheet.com/?workspace=<uuid>#/designer/<workflow>
