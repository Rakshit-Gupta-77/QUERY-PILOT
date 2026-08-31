import structlog
from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.general_rate_limit import GeneralRateLimitMiddleware
from app.core.logging_config import configure_logging
from app.core.security_headers import SecurityHeadersMiddleware

configure_logging()
logger = structlog.get_logger(__name__)

if settings.is_production:
    # Fail fast and loud rather than silently serving with an insecure
    # default secret or no error monitoring — this is deliberately a hard
    # crash at import time, not a warning that's easy to miss in a log stream.
    problems = settings.validate_for_production()
    if problems:
        raise RuntimeError("Refusing to start in production with unsafe configuration:\n" + "\n".join(f"  - {p}" for p in problems))

if settings.sentry_dsn:
    import sentry_sdk

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        traces_sample_rate=0.1,
        send_default_pii=False,
    )

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)
if settings.is_production:
    # Scoped to production only — in dev/test, every request would share one
    # Redis-backed counter keyed by client IP, and a fast test run alone can
    # exceed a per-minute ceiling that's meant to catch scripted abuse, not
    # normal traffic.
    app.add_middleware(GeneralRateLimitMiddleware)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code, content={"error": {"message": exc.detail, "status": exc.status_code}})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"error": {"message": "Validation failed", "status": 422, "details": jsonable_encoder(exc.errors())}},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", path=request.url.path, error=str(exc))
    try:
        from app.core.database import AsyncSessionLocal
        from app.models.audit import ErrorLog

        async with AsyncSessionLocal() as db:
            db.add(
                ErrorLog(
                    path=request.url.path,
                    method=request.method,
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    error_message=str(exc)[:4000],
                )
            )
            await db.commit()
    except Exception:  # noqa: BLE001 -- never let error-log persistence itself break error reporting
        logger.error("error_log_persist_failed", path=request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": {"message": "An unexpected error occurred", "status": 500}},
    )


@app.get("/health", tags=["system"])
async def health():
    return {"status": "ok"}


@app.get("/ready", tags=["system"])
async def ready():
    from sqlalchemy import text

    from app.core.database import engine
    from app.core.rate_limit import get_redis

    problems = []
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 -- surfaced in the response body, not swallowed
        problems.append(f"database: {exc}")

    try:
        await get_redis().ping()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"redis: {exc}")

    if problems:
        return JSONResponse(status_code=503, content={"status": "not_ready", "detail": problems})
    return {"status": "ready"}


app.include_router(api_router, prefix=settings.api_v1_prefix)
