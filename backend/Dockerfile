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

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4", "--proxy-headers", "--forwarded-allow-ips=*"]
