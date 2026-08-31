# QueryPilot Private Agent

A small Go binary that runs **inside your own network**, connects to your
PostgreSQL database with credentials you control, and reports collected
metadata back to QueryPilot over an outbound HTTPS connection it initiates
itself. Use this instead of a direct connection when you don't want to give
QueryPilot's backend network access or credentials to your database.

## What it does — and doesn't do

- **Never sends your database credentials anywhere.** They're passed to this
  process at startup (flag/env var) and held in memory only.
- **Outbound-only.** The agent polls the backend; the backend never connects
  to the agent. No inbound port needs to be opened on your side.
- **Read-only.** It collects `pg_stat_statements` rows and runs
  `EXPLAIN (ANALYZE, FORMAT JSON)` over statements the backend asks it to
  analyze — and only after independently re-validating locally
  (`internal/allowlist`) that the statement is a single read-only
  `SELECT`/`WITH`. It has no code path that can run `INSERT`/`UPDATE`/
  `DELETE`/DDL, and it never executes AI-generated SQL directly — the
  backend's Gemini integration only ever produces suggestions for a human to
  review; nothing it generates reaches this agent as something to execute.
- **Stores one secret at rest:** its own API key, in
  `~/.querypilot-agent/state.json` (owner-only file permissions), used only to
  authenticate itself to the backend. Nothing else.

## Install

### 1. Build (or download a release binary)

Requires Go 1.23+.

```bash
cd agent
go build -o querypilot-agent .          # querypilot-agent.exe on Windows
```

### 2. Get an enrollment token

In the QueryPilot dashboard: **Databases → Connect via private agent**, fill
in the connection's display name/host/port/database/username (for display
only — the agent uses its own `--pg-*` flags to actually connect), and copy
the generated command. The enrollment token it contains is single-use and
expires after 1 hour.

### 3. Run it

```bash
export QUERYPILOT_AGENT_PG_PASSWORD=your-read-only-password   # never pass this as a flag — it would show up in `ps`/process listings
./querypilot-agent \
  --backend-url=https://api.querypilot.dev \
  --enrollment-token=<from the dashboard> \
  --pg-host=localhost --pg-port=5432 --pg-database=mydb --pg-user=querypilot_readonly
```

On success it prints `enrolled as agent <id>` and saves its API key to
`~/.querypilot-agent/state.json`. On every subsequent run, drop
`--enrollment-token` — the agent reuses its saved key automatically. Re-enroll
(dashboard → **Re-enroll**) only if you need to rotate that key.

We recommend a PostgreSQL role with `pg_read_all_stats` and `SELECT` on the
tables you want analyzed — never a superuser.

### 4. Run it as a service

**systemd** (`/etc/systemd/system/querypilot-agent.service`):

```ini
[Unit]
Description=QueryPilot private agent
After=network-online.target

[Service]
Environment=QUERYPILOT_AGENT_PG_PASSWORD=your-read-only-password
ExecStart=/usr/local/bin/querypilot-agent --backend-url=https://api.querypilot.dev --pg-host=localhost --pg-port=5432 --pg-database=mydb --pg-user=querypilot_readonly
Restart=on-failure
RestartSec=5
User=querypilot-agent

[Install]
WantedBy=multi-user.target
```

Docker:

```dockerfile
FROM golang:1.23-alpine AS build
WORKDIR /src
COPY . .
RUN go build -o /querypilot-agent .

FROM alpine:3.20
COPY --from=build /querypilot-agent /usr/local/bin/querypilot-agent
ENTRYPOINT ["querypilot-agent"]
```

## Flags

| Flag | Default | Description |
|---|---|---|
| `--backend-url` | *(required)* | QueryPilot API base URL. Use `https://` in production. |
| `--enrollment-token` | | One-time token from the dashboard. Only needed the first time. |
| `--state-file` | `~/.querypilot-agent/state.json` | Where the API key is persisted after enrollment. |
| `--pg-host` | `localhost` | PostgreSQL host. |
| `--pg-port` | `5432` | PostgreSQL port. |
| `--pg-database` | | PostgreSQL database name. |
| `--pg-user` | | PostgreSQL username. |
| `--pg-sslmode` | `prefer` | `sslmode` passed to the driver. |
| `--heartbeat-interval` | `30s` | How often to report status. |
| `--stats-interval` | `60s` | How often to collect + report `pg_stat_statements`. |
| `--poll-interval` | `5s` | How often to check for pending EXPLAIN requests. |

`QUERYPILOT_AGENT_PG_PASSWORD` (env var, not a flag) — your database password.

## Reconnection & status

Every loop (heartbeat, stats, commands) retries independently on its own
ticker — a temporary outage of either the backend or your local Postgres just
means the next tick tries again; the process doesn't exit. The dashboard shows
an agent as **CONNECTED** if it has heartbeated within the last 2 minutes
(4x the default heartbeat interval), **DISCONNECTED** otherwise, and
**PENDING** if it has never enrolled/heartbeated at all.

## Development

```bash
go build ./...
go vet ./...
go test ./...          # internal/collector's tests need a reachable Postgres — see backend/README.md's dev stack
gofmt -l .              # should print nothing
```
