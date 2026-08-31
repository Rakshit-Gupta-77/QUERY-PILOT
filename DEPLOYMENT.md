# Production Deployment

This is the operational counterpart to the README — read that first for local
dev. This document covers what changes going from a laptop to production.

## Before you deploy: required configuration

`app.core.config.Settings.validate_for_production()` runs automatically at
startup (`app/main.py`) whenever `ENVIRONMENT=production`, and **refuses to
start** if any of these are missing or still using their insecure dev
defaults:

- `JWT_SECRET` — generate with `python -c "import secrets; print(secrets.token_urlsafe(64))"`. Never reuse the value from `.env.example` or any dev `.env`.
- `ENCRYPTION_KEY` — generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. This encrypts every stored customer database password and Slack bot token (`app/core/security.py::encrypt_secret`) — **losing this key makes every stored credential permanently unrecoverable**, and rotating it requires re-entering every customer's credentials. Back it up like you'd back up a database.
- `FRONTEND_URL` — must be `https://`, not `http://`. This is also the app's *only* allowed CORS origin (`app/main.py`'s `CORSMiddleware`) — get it wrong and the frontend can't call the API at all.
- `SENTRY_DSN` — without it, unhandled exceptions are still caught (returned as a generic 500, logged, and written to the `error_logs` table — see Monitoring below) but never reach external alerting.

## Secrets management

Every secret in `.env.example` (Stripe, Gemini, GitHub, Slack, AWS, JWT,
encryption key, database/Redis URLs with embedded credentials) must reach the
running containers as environment variables — **never baked into an image
layer or committed to git** (both `.env` and `.env.*` are gitignored; keep it
that way). In rough order of preference:

1. **Your cloud provider's secret manager** (AWS Secrets Manager / Parameter
   Store, GCP Secret Manager, Azure Key Vault) injected as environment
   variables at container start. This is the only option here with built-in
   rotation and access auditing.
2. **Your orchestrator's native secret objects** (Kubernetes `Secret`, ECS
   task definition `secrets:`, Docker Swarm secrets) if you're not using a
   cloud secret manager directly.
3. **A single `.env.production` file**, used by `docker-compose.prod.yml` —
   the minimum viable option for a single-host deployment. Restrict its
   permissions (`chmod 600`), keep it off the image, and treat server access
   as equivalent to secret access.

Rotate `JWT_SECRET` by deploying the new value — all existing access/refresh
tokens are invalidated immediately (everyone has to log in again; there's no
graceful dual-secret transition built in). Rotating `ENCRYPTION_KEY` requires
decrypting every stored secret with the old key and re-encrypting with the
new one in a migration — there's no built-in tool for this yet; treat the key
as effectively permanent once real customer credentials are encrypted with it.

## Database

- **Migrations**: `alembic upgrade head`, run once before the new backend
  version starts serving traffic (the dev `docker-compose.yml`'s backend
  command already does this on every start — `docker-compose.prod.yml`
  deliberately does *not*, since running migrations from every replica on
  every restart is a race condition once you're running more than one backend
  instance; run it as a separate one-shot step in your deploy pipeline
  instead: `docker compose -f docker-compose.prod.yml run --rm backend alembic upgrade head`).
- **Zero-downtime migrations**: Alembic migrations in this repo are plain
  additive changes so far (new tables, nullable/defaulted new columns) — safe
  to run before the new code deploys. If you ever need a genuinely breaking
  change (renaming/dropping a column a running old version still reads), split
  it into two deploys: one that adds the new shape and dual-writes, one
  (later) that removes the old shape once every replica is on the new code.
- **Connection pooling**: configurable via `DB_POOL_SIZE` (default 10),
  `DB_MAX_OVERFLOW` (default 20), `DB_POOL_RECYCLE_SECONDS` (default 1800) —
  see `app/core/config.py`. `pool_recycle` matters most behind a managed
  database or load balancer that silently drops idle connections; keep it
  comfortably under whatever idle timeout your DB/LB enforces.
- **Managed vs. self-hosted**: `docker-compose.prod.yml` does not include a
  `postgres` service — past a few users, a managed database (RDS, Cloud SQL,
  a managed Postgres provider) that handles backups/failover/patching for you
  is worth the cost. If you do self-host Postgres, `pg_stat_statements` must
  be in `shared_preload_libraries` (a server restart is required to change
  this — see `docker-compose.yml`'s `postgres` service for the flag), or
  query-intelligence collection silently reports "not available" instead of
  failing loudly.

## Backups & recovery

Nothing in this repo runs backups for you — that's the hosting platform's or
your managed database's job. What to back up and how urgently:

- **Postgres** (`DATABASE_URL`): everything — users, workspaces, encrypted
  credentials, billing state, audit logs. Daily automated backups at minimum,
  point-in-time recovery if your provider offers it (RDS/Cloud SQL both do).
  Losing this is losing the business's data.
- **`ENCRYPTION_KEY`**: back this up completely separately from the database
  (a secret manager, not a database backup) — a Postgres backup without the
  matching encryption key is useless for every encrypted column in it.
- **Redis**: not durable data — rate-limit counters and ARQ's job queue.
  Losing it resets rate limits and drops in-flight background jobs (trial
  expiry checks, etc.), but nothing is unrecoverable; a fresh Redis instance
  is enough to recover.
- **Test your restore, not just your backup.** A backup you've never restored
  from is a hypothesis, not a plan.

## HTTPS / TLS / domain

This app doesn't terminate TLS itself — uvicorn serves plain HTTP inside the
container. Put a reverse proxy or your cloud load balancer in front that:

1. Terminates TLS (a managed cert from your LB, or Caddy/nginx +
   Let's Encrypt if self-hosting the proxy).
2. Forwards `X-Forwarded-For` / `X-Forwarded-Proto` — the backend's
   `production` Dockerfile stage already runs uvicorn with `--proxy-headers
   --forwarded-allow-ips=*` so it trusts and reads those headers for the real
   client IP (used by rate limiting and the audit log's `ip_address`) and
   scheme. If you front it with something that *doesn't* strip/set these
   headers itself first, an external client could spoof its own IP for rate
   limiting — make sure your edge (LB/CDN) is the one setting them, not
   passing through whatever the client sent.
3. Points `FRONTEND_URL` at the real `https://` domain your frontend is
   served from, and the frontend's `VITE_API_BASE_URL` build arg at the real
   `https://` API domain.

## Monitoring & alerting

- **Errors**: Sentry (`SENTRY_DSN`) for real-time alerting on unhandled
  exceptions, `send_default_pii=False` set explicitly. Every unhandled
  exception is *also* persisted to the `error_logs` table regardless of
  whether Sentry is configured (`app/main.py`'s exception handler), queryable
  live via the admin dashboard's Errors tab — useful for a quick look without
  leaving the app, though Sentry remains the tool for actual paging/alerting.
- **Structured logs**: `app/core/logging_config.py` emits JSON in production
  (console-formatted otherwise) — point your log aggregator (CloudWatch Logs,
  Datadog, an ELK stack) at container stdout; nothing writes to a local file.
- **Health checks**: `GET /health` (liveness — always 200 if the process is
  up, used by both Dockerfiles' `HEALTHCHECK` and safe for a load balancer's
  frequent polling) vs. `GET /ready` (readiness — checks real Postgres and
  Redis connectivity, returns 503 with which dependency failed if either is
  down; point your orchestrator's readiness probe here, not `/health`, so a
  DB outage takes the instance out of rotation instead of serving 500s).
- **Business metrics**: the admin dashboard's Overview/Revenue/AI-usage tabs
  (`/api/v1/admin/system-health`, `/subscriptions/overview`, `/usage/ai`) are
  computed live from real data — point an external uptime/synthetic monitor
  at them if you want alerting on top of what Sentry/logs already cover.

## Rate limiting

Two independent layers, both Redis-backed (`app/core/rate_limit.py`):

- **Auth-specific** (`RATE_LIMIT_LOGIN_PER_MINUTE`,
  `RATE_LIMIT_SIGNUP_PER_HOUR`, `RATE_LIMIT_PASSWORD_RESET_PER_HOUR`) — narrow
  limits on brute-force/enumeration-prone endpoints specifically.
- **General** (`API_RATE_LIMIT_PER_MINUTE`, default 300/min per IP) — a
  coarser backstop across the whole API, active only when
  `ENVIRONMENT=production` (`app/core/general_rate_limit.py`; disabled in
  dev/test so a normal local session or test run never trips it). `/health`
  and `/ready` are always exempt so your load balancer's own probing can
  never be rate-limited into reporting the service unhealthy.

Tune both sets of limits to real traffic before launch — the defaults are
reasonable starting points, not measured against your actual usage.

## CI/CD

`.github/workflows/ci.yml` runs on every push/PR: backend tests + lint +
migration check, frontend typecheck + lint + build, the Go agent's tests +
vet + gofmt, and a build-only check of both production Docker images (this
last one is what caught a real stale dependency pin during Phase 6 hardening
— every install up to that point had been incremental, never a genuine
from-scratch `pip install`). None of these jobs push an image anywhere or
deploy — wire that up as a separate workflow once you have a real registry
and target environment; the shape would be: build with
`docker/build-push-action` (`push: true`, tagged with the commit SHA),
push to your registry, then trigger your orchestrator's deploy (ECS service
update, `kubectl set image`, a webhook to your PaaS) — deliberately not
included here since it depends entirely on infrastructure this repo doesn't
have an opinion on yet.

## Scaling notes

- **Backend**: stateless — sessions live in Postgres (`sessions` table) and
  JWTs, not in-process memory, so it scales horizontally with zero sticky-
  session requirements. The `production` Dockerfile stage runs 4 uvicorn
  worker processes per container; scale further by running more container
  replicas behind your load balancer, not by cranking worker count
  indefinitely on one host.
- **Worker** (ARQ): also stateless and horizontally scalable — run multiple
  replicas of the `worker` service for more background-job throughput;
  they coordinate through Redis, not through each other.
- **Frontend**: static files behind nginx — trivially horizontally scalable,
  or move it to a CDN/static host (S3+CloudFront, Cloudflare Pages, Vercel)
  entirely once you outgrow a single nginx container; it never talks to
  Postgres/Redis directly, only to the backend API.
