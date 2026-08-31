"""Baseline security response headers (spec: production security headers).

None of these replace TLS termination, which is the deployment's job (see
agent/README.md-style deployment docs in the repo root's DEPLOYMENT.md) — this
middleware only adds the headers a browser can act on once a response arrives."""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if settings.is_production:
            # Only sent over HTTPS in production — meaningless (and potentially
            # confusing) to send over the plain-http local dev server.
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response
