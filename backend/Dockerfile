# Default (untargeted) build stays exactly what local dev's docker-compose.yml
# already expects — `build: ./backend` with no target. docker-compose.yml
# overrides CMD anyway (runs migrations + seed + --reload), so this stage's
# own CMD only matters for the `production` stage below, and for anyone
# running this image directly without an override.
FROM python:3.10-slim AS base

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements/base.txt requirements/base.txt
RUN pip install --no-cache-dir -r requirements/base.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# Production target — `docker build --target production`. Same dependencies
# and code as `base`, hardened: runs as a non-root user, multiple uvicorn
# workers, --proxy-headers so client IPs/scheme are read correctly from
# X-Forwarded-* behind a load balancer (needed for rate limiting and the
# audit log's ip_address to reflect the real client, not the LB), and a
# HEALTHCHECK using the plain stdlib (no extra dependency) against the same
# /health route app.main already exposes.
FROM base AS production

RUN groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && chown -R app:app /app

USER app

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=3).status == 200 else 1)"

# JSON-array form with a single "sh -c" script (not a bare word list) so the
# && chain is interpreted by a real shell. Platforms like Render that let you
# override the start command via a plain text field don't reliably preserve
# this quoting themselves — baking it into the image's own default CMD avoids
# depending on that. Migrations/seed are safe to re-run on every boot.
#
# Worker count reads ${WEB_CONCURRENCY}, not a hardcoded number: Render (and
# similar platforms) already export it sized to the instance's actual RAM/CPU
# (e.g. 1 on a 512Mi free-tier box) — 4 hardcoded workers there OOM-kills the
# container, since each is a full copy of the FastAPI + SQLAlchemy process.
# Falls back to 4 for bare `docker run` outside such a platform.
CMD ["sh", "-c", "alembic upgrade head && python -m app.scripts.seed_plans && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-4} --proxy-headers --forwarded-allow-ips=*"]
