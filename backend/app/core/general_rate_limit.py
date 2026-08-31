"""A coarse, per-IP request ceiling across the whole API (spec: production
rate limiting) — distinct from the auth-specific limits in app.api.v1.endpoints
.auth, which target brute-force/enumeration on those specific endpoints. This
is a blunter backstop against scripted abuse of any endpoint. Health/readiness
checks are exempt so a load balancer's own probing traffic can never trip it."""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.rate_limit import RateLimitExceeded, enforce_rate_limit

_EXEMPT_PATHS = {"/health", "/ready"}


class GeneralRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _EXEMPT_PATHS:
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        try:
            await enforce_rate_limit(
                key=f"ratelimit:api:{client_ip}",
                limit=settings.api_rate_limit_per_minute,
                window_seconds=60,
            )
        except RateLimitExceeded:
            return JSONResponse(
                status_code=429,
                content={"error": {"message": "Too many requests, please try again later", "status": 429}},
            )
        except Exception:  # noqa: BLE001 -- a Redis outage should never take the whole API down with it
            return await call_next(request)

        return await call_next(request)
