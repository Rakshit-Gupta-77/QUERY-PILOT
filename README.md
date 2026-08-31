# QueryPilot

**Your AI Database Performance Engineer.**

QueryPilot is a SaaS product that connects to a customer's PostgreSQL database,
discovers slow queries and execution-plan bottlenecks, and uses Google Gemini — backed
by deterministic PostgreSQL telemetry (`pg_stat_statements`, `EXPLAIN ANALYZE`,
schema/index metadata) — to recommend, validate, and benchmark optimizations.

> **Status:** All 6 phases of the original spec are implemented and tested
> end-to-end: foundation/auth/RBAC/trial, database connections + query
> intelligence, AI recommendations + benchmarking, monitoring/alerts, Stripe
> billing, GitHub/Slack integrations, a private Go agent, a platform admin
> dashboard, and production deployment hardening (structured logging,
> security headers, rate limiting, connection pooling, hardened multi-stage
> Docker images, CI covering backend/frontend/agent/Docker builds). See
> [Roadmap](#roadmap) for what's still explicitly out of scope, and
> `DEPLOYMENT.md` for what to configure before actually deploying.

## Architecture

```
React (Vite/TS/Tailwind)  →  FastAPI (modular monolith)  →  PostgreSQL (app data)
                                      ↓
                                    Redis  →  ARQ worker (background jobs, cron)
```

- **Frontend** — React + TypeScript + Vite + Tailwind, TanStack Query, Zustand,
  React Hook Form + Zod, React Router.
- **Backend** — FastAPI + SQLAlchemy 2.x (async) + Alembic, Argon2id password
  hashing, JWT access/refresh tokens, Redis-backed rate limiting.
- **Worker** — ARQ, same codebase as the API, runs scheduled jobs (e.g. trial
  expiry).
- **App database** — PostgreSQL. This stores QueryPilot's own SaaS metadata
  only (users, workspaces, subscriptions, ...) — never a customer's actual
  database contents.
- **AI** — Google Gemini (`google-genai`, forced structured JSON output via
  `response_schema=`). The original spec called for Claude; this was switched
  at the user's explicit request. `app/services/ai/` is provider-isolated —
  swapping back or supporting both means changing `llm_client.py` only.
- **Billing** — Stripe (`stripe` Python SDK, async client methods). Checkout
  Session for new subscriptions, Billing Portal for upgrade/downgrade/cancel,
  webhooks (signature-verified, idempotent via `processed_webhook_events`) keep
  `Subscription.status`/`plan_id`/period fields in sync. The frontend never
  sets or trusts subscription state itself — every check is re-derived
  server-side from the database on every request.
- **GitHub** — a GitHub App (not a classic OAuth App), so repository access
  is scoped to exactly what the customer selects during install, and is
  revocable from either side. We never store a GitHub token: installation
  access tokens are minted on demand (1-hour lifetime) from the app's own
  short-lived JWT (`app/services/github/app_client.py`, RS256 via PyJWT +
  `cryptography`, already a dependency). Repository review is static-only —
  SQL/migration files are parsed with the same SQLGlot-based safety
  classifier used elsewhere, no execution, and Gemini only ever produces a
  read-only summary; nothing is ever pushed or modified in the customer's repo.
- **Slack** — standard OAuth v2 (`oauth.v2.access`), raw `httpx` calls against
  Slack's Web API (no `slack_sdk` dependency needed for this scope). Unlike
  GitHub's installation tokens, Slack bot tokens don't expire, so the token
  IS stored — encrypted at rest with the same Fernet scheme used for customer
  database passwords. Alert delivery hooks into the single existing
  `MonitoringService._create_alert` call site, so it automatically inherits
  that path's no-duplicate-spam guarantee (alerts are only ever created on a
  real state transition) rather than needing its own dedup logic. Delivery is
  best-effort: a Slack failure is logged, never breaks in-app alert creation.
- **Private agent** (`agent/`) — a standalone Go binary (see `agent/README.md`
  for install/config), for customers who don't want to give the SaaS backend
  direct network access or credentials to their database. It runs the same
  `pg_stat_statements` query the backend's direct-connect path runs, and
  `EXPLAIN (ANALYZE, FORMAT JSON)` over statements the backend asks it to
  analyze — always re-validated locally as a single read-only SELECT/WITH
  before running (`agent/internal/allowlist`), independent of whatever the
  backend already checked. Outbound-only: the agent polls the backend on
  three independent tickers (heartbeat/stats/commands); the backend never
  connects to the agent. Ingested data flows into the exact same
  fingerprint/metric/regression-detection/rule-engine pipeline direct-connect
  collection uses (`app/services/agent_service.py`), so the rest of the app
  can't tell the two modes apart.
- **Admin dashboard** — a completely separate authorization axis from
  workspace RBAC: `User.is_superadmin` (checked by
  `app.api.deps.require_platform_admin`), not any workspace role, gates every
  `/api/v1/admin/*` endpoint — a workspace OWNER has no more access here than
  anyone else. There is deliberately no API path that sets the flag; the
  first (and every subsequent) admin is granted out-of-band via
  `app/scripts/promote_admin.py`, run directly against the database. Revenue/
  MRR, AI cost tracking, and "failed integrations" are computed live from
  real data (Subscription/Plan, OptimizationRecommendation, DatabaseConnection/
  Agent), never hard-coded. A new lightweight audit log
  (`app/services/audit_service.py`) captures auth events, workspace
  membership changes, and admin actions on other accounts (including
  suspend/unsuspend of themselves being audited); a new error log captures
  every unhandled exception the API raises.
- **Production hardening** — see `DEPLOYMENT.md` for the full operational
  picture. In the code: configurable DB connection pooling
  (`DB_POOL_SIZE`/`DB_MAX_OVERFLOW`/`DB_POOL_RECYCLE_SECONDS`), a
  fail-fast production config check (`Settings.validate_for_production()`,
  refuses to start with a dev-default secret, missing encryption key,
  non-https frontend URL, or no Sentry DSN), structured JSON logging in
  production vs. readable console logging in dev (`app/core/logging_config.py`),
  security response headers on every request (`app/core/security_headers.py`),
  a general per-IP rate limit backstop active only in production
  (`app/core/general_rate_limit.py` — scoped that way deliberately, since a
  shared dev/test environment would trip a single global counter almost
  immediately), a `/ready` endpoint that actually checks Postgres and Redis
  connectivity (not just "the process is up"), and hardened multi-stage
  Docker images (`backend/Dockerfile`, `frontend/Dockerfile` — non-root user,
  a real nginx-served static build for the frontend, HEALTHCHECKs) verified
  by actually building and running both, not just written and trusted.

See `backend/app/` for the module layout: `api/` (routers) → `services/`
(business logic) → `repositories/` (data access) → `models/` (SQLAlchemy).

## Local development

### Prerequisites

- Docker Desktop
- Node.js 20+ (for running the frontend outside Docker, optional)
- Python 3.10+ (for running the backend outside Docker, optional)

### Quick start (Docker)

```bash
cp .env.example .env
docker compose up --build
```

This starts Postgres, Redis, a demo Postgres instance (for the future public
demo mode), the FastAPI backend (auto-runs migrations + plan seed on boot),
the ARQ worker, and the Vite dev server.

- Frontend: http://localhost:5173
- Backend: http://localhost:8000 (docs at `/docs`)

> **Port note:** the app's Postgres container publishes on host port **5442**,
> not 5432, to avoid clashing with a native PostgreSQL install some
> developers already have running locally. Inside Docker, services still talk
> to Postgres on the standard internal port 5432 via the `postgres` hostname.

### Running the backend natively on Windows (without Docker)

psycopg's async driver is incompatible with Windows' default `ProactorEventLoop`.
Use the provided entrypoint, which sets the correct event loop policy *before*
uvicorn creates its loop (setting it inside `app/main.py` is too late — uvicorn's
CLI creates the loop before importing the app):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements\dev.txt
copy ..\.env.example .env
# with postgres/redis already running (e.g. `docker compose up -d postgres redis`):
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app.scripts.seed_plans
.venv\Scripts\python run.py
```

On Linux/macOS the Windows event-loop issue doesn't exist — running
`uvicorn app.main:app --reload` directly works fine.

`run.py` intentionally runs without `--reload`: uvicorn's autoreload on Windows
uses `multiprocessing` (no `fork()`), and if a worker isn't cleanly torn down,
a restart can fail to rebind the port while the orphaned old worker keeps
serving stale code with no obvious error — it'll look like your changes
aren't taking effect. Restart `run.py` manually after edits, or use
`docker compose up` (Linux containers, where `--reload` works normally).

### Troubleshooting: `docker compose build` fails behind a TLS-inspecting proxy

If `pip install` or `npm ci` fail during the Docker build with certificate
errors (`CERTIFICATE_VERIFY_FAILED`, `UNABLE_TO_VERIFY_LEAF_SIGNATURE`) — or
`npm ci` fails with the unrelated-looking `Exit handler never called!` error,
which is what that same certificate failure looks like from `npm ci` — your
network is intercepting TLS (common on corporate networks and some sandboxes).
This is a network issue, not a bug in the Dockerfiles. Fix it by trusting your
network's CA, or as a local-only workaround:

```dockerfile
# backend/Dockerfile
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements/base.txt

# frontend/Dockerfile
RUN npm config set strict-ssl false && npm ci
```

Don't commit either workaround — it weakens TLS verification for everyone who
builds the image. Apply it locally only, or better, install your network's CA
certificate into the build environment.

### Database migrations

```bash
cd backend
alembic revision --autogenerate -m "description"
alembic upgrade head
```

### Seeding plans

Plan limits (trial/pro/team/business/enterprise) are configuration, not
hard-coded logic. Re-run the seed script whenever you change
`app/scripts/seed_plans.py`:

```bash
python -m app.scripts.seed_plans
```

## Testing

### Backend

Real integration tests against Postgres + Redis (no mocking of the database):

```bash
cd backend
pytest
```

Covers: signup/login/refresh/logout, email verification, password reset,
rate limiting, workspace creation with trial subscription, RBAC (role
hierarchy, cross-workspace isolation, last-owner protection), database
connection management (create/test/discover/delete, plan limit enforcement,
password never returned, cross-workspace isolation), query intelligence
(SQL safety classification, EXPLAIN execution against a real Postgres,
rule-engine findings, pg_stat_statements collection ranked by total exec time),
AI recommendations (structured Gemini output, SQL safety re-validation on
every AI-suggested statement, real EXPLAIN ANALYZE benchmarking, human
approval required before any index is actually created), monitoring
(regression detection via incremental pg_stat_statements deltas — not raw
cumulative means — deterministic 0-100 health score, in-app + email alerts,
alert-on-transition connection-failure detection).

`pg_stat_statements` needs `shared_preload_libraries` set at the Postgres
server level — `docker-compose.yml`'s `postgres` service is configured for
this so local dev and the test suite have real data to collect. A CI Postgres
service container can't override Postgres startup flags, so
`test_collect_stats_and_rank_by_impact` skips itself there instead of failing.

AI recommendation tests mock the Gemini API call itself (asserting on our own
prompt-construction, safety-filtering, and persistence logic) — a real call
still needs a valid `GEMINI_API_KEY` in `.env`. One test intentionally runs
with no key configured, to exercise the real "AI service unavailable" error
path end-to-end.

### Frontend

```bash
cd frontend
npx tsc --noEmit     # type check
npm run build        # production build
npm run lint         # oxlint
```

### End-to-end

Requires the full stack running (`docker compose up` or the native steps
above) — this is a real browser test against the real API, not mocked:

```bash
cd frontend
npx playwright install chromium   # first time only
npm run test:e2e
```

## Security notes (read before deploying)

- Passwords are hashed with Argon2id. Never log passwords, JWT secrets,
  database credentials, or third-party API keys.
- `workspace_id` is always re-verified server-side against the authenticated
  user's memberships (`app/api/deps.py::get_workspace_membership`) — never
  trust a workspace ID from the client.
- Database credentials for customer connections are encrypted at rest
  (`app/core/security.py::encrypt_secret`, Fernet) and are never returned by
  any API response or sent anywhere but the customer's own database server.
- Set `JWT_SECRET` and `ENCRYPTION_KEY` to real random values before deploying
  anywhere beyond local dev — the defaults in `.env.example` are not secure.

## Roadmap

Implemented:
- [x] Monorepo foundation, Docker Compose, CI
- [x] Signup / login / email verification / password reset / sessions
- [x] Workspaces, RBAC (OWNER/ADMIN/DEVELOPER/VIEWER), team management
- [x] Configurable plans + 14-day trial provisioning
- [x] Redis-backed rate limiting on auth endpoints
- [x] Background worker (ARQ) with scheduled trial expiry
- [x] PostgreSQL connection management (encrypted credentials, test connection,
      read-only schema discovery: tables/columns/indexes/foreign keys), plan
      database-limit enforcement
- [x] Query intelligence: SQLGlot-based fingerprinting + SQL safety
      classification, safe EXPLAIN (ANALYZE only for plain SELECTs),
      deterministic rule engine (seq scan on large table, bad row estimates,
      expensive/disk sorts, expensive nested loops, function-blocks-index,
      SELECT *), pg_stat_statements collection ranked by total exec time
- [x] AI recommendations (Gemini, forced structured output): summary, root
      causes, index/query-rewrite suggestions, tradeoffs, risks, confidence —
      every piece of AI-suggested SQL is independently re-validated before
      it's shown or ever allowed to run. Query-rewrite benchmarking is
      read-only and unrestricted; applying an index requires ADMIN+ role and
      an explicit approval flag, runs for real, and records a rollback
      (`DROP INDEX`) plus the real before/after EXPLAIN ANALYZE numbers —
      never a fabricated estimate
- [x] Monitoring: performance regression detection (incremental
      pg_stat_statements deltas, so a slow window can't hide inside a
      cumulative average), a 5-category 0-100 database health score computed
      entirely from real collected data (never a placeholder category),
      in-app alerts + optional email for regressions and connection failures
      (only on a healthy→failing transition, not every failed test attempt)
- [x] Stripe billing: Checkout for new subscriptions, Billing Portal for
      upgrade/downgrade/cancel, signature-verified + idempotent webhook
      handling (checkout completed, subscription updated/deleted, invoice
      payment succeeded/failed — the latter also raises an in-app + email
      alert and moves the subscription to `PAST_DUE`), and backend-enforced
      per-billing-period usage limits (databases, query analyses, AI
      optimizations) driven entirely by the `Plan` table — never hard-coded
- [x] GitHub App integration: secure install flow (state-token CSRF-protected,
      short-lived JWT app auth, on-demand installation tokens — no GitHub
      token ever stored at rest), repository listing scoped to the
      installation, static SQL/migration-file review (SQLGlot safety
      classification + an optional read-only Gemini summary, no execution,
      never auto-modifies or pushes code), and a disconnect flow that
      uninstalls the app
- [x] Slack integration: OAuth v2 connect (state-token CSRF-protected),
      encrypted-at-rest bot token, a channel picker for the notification
      destination, per-alert-type preference toggles (regressions, connection
      failures, payment failures), a test-message endpoint, and a disconnect
      flow that revokes the token — delivery reuses the existing alert
      pipeline's dedup guarantee, so it can never duplicate-spam a channel
- [x] Private Go agent (`agent/`): enrollment (single-use, 1-hour JWT),
      heartbeat/status reporting, `pg_stat_statements` collection feeding the
      same pipeline direct-connect databases use, EXPLAIN-on-request with a
      locally-enforced read-only allowlist, key rotation, and a dashboard
      flow to connect a database in agent mode instead of direct-connect —
      verified end-to-end with a real compiled binary against the real dev
      backend and Postgres, not just unit tests
- [x] Admin dashboard: platform-admin RBAC (`User.is_superadmin`, granted only
      out-of-band via a script — never through the API), users (with
      suspend/unsuspend), workspaces, subscription/MRR overview, Gemini
      usage + cost tracking, database connections, private agent status,
      failed integrations, cross-workspace alerts, error logs, and an audit
      log covering auth events, membership changes, and admin actions —
      every number computed live from real data, verified against a real
      promoted admin account, not just unit tests
- [x] Production deployment hardening: connection pooling, fail-fast
      production config validation, structured JSON logging, security
      headers, a production-scoped general rate limit, a real dependency-
      checking `/ready` endpoint, hardened multi-stage Docker images for both
      backend and frontend (non-root, nginx, HEALTHCHECKs), CI extended to
      the Go agent and to actually building both production images, and a
      `DEPLOYMENT.md` covering secrets management/backups/HTTPS/monitoring/
      scaling. Also fixed a real latent bug this work surfaced: `base.txt`
      pinned `pydantic==2.10.4`, incompatible with `google-genai`'s actual
      `>=2.12.5` requirement — invisible locally because every dependency had
      been installed incrementally into an already-resolved `.venv`, never
      from a clean `pip install -r requirements/base.txt` until this phase's
      Docker build verification caught it

Not yet built:
- [ ] API keys (for the `api_access` plan feature already tracked on `Plan`)
- [ ] Go-based private agent
- [ ] Admin dashboard, production deployment (AWS ECS/RDS/ElastiCache)

## Environment variables

See `.env.example` at the repo root for the full list (database, Redis, JWT,
Stripe, Gemini, Resend, GitHub, Slack, Sentry, AWS). Never commit a real
`.env` file.
