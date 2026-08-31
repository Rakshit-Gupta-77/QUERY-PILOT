from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"
    app_name: str = "QueryPilot"
    api_v1_prefix: str = "/api/v1"
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"

    database_url: str = "postgresql+psycopg://querypilot:querypilot@localhost:5432/querypilot"
    demo_database_url: str = "postgresql://demo_readonly:demo_readonly@localhost:5433/demo"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "dev-only-insecure-secret"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    encryption_key: str = ""

    gemini_api_key: str = ""
    # gemini-3.7-flash is newer/"new Stable" per Google's docs, but was returning
    # 503 "high demand" errors in testing; gemini-2.5-flash is verified working
    # end-to-end. Switch back once 3.7's availability settles down.
    gemini_model: str = "gemini-2.5-flash"

    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_publishable_key: str = ""
    stripe_price_pro: str = ""
    stripe_price_team: str = ""
    stripe_price_business: str = ""

    resend_api_key: str = ""
    email_from: str = "QueryPilot <noreply@querypilot.dev>"

    github_app_id: str = ""
    github_app_slug: str = ""
    github_private_key: str = ""
    github_webhook_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""

    slack_client_id: str = ""
    slack_client_secret: str = ""
    slack_signing_secret: str = ""

    sentry_dsn: str = ""

    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-1"
    aws_s3_bucket: str = "querypilot-reports"

    rate_limit_login_per_minute: int = 5
    rate_limit_signup_per_hour: int = 10
    rate_limit_password_reset_per_hour: int = 5

    trial_days: int = 14
    trial_database_limit: int = 2
    trial_analysis_limit: int = 100
    trial_ai_optimization_limit: int = 25
    trial_history_retention_days: int = 7

    # Connection pooling. SQLAlchemy's own defaults (pool_size=5, max_overflow=10,
    # no recycle) are fine for local dev but too small for a production API
    # process, and with no pool_recycle a long-lived connection can be silently
    # killed by an intermediate load balancer/proxy's idle timeout, surfacing as
    # a mysterious "connection closed" error under low traffic. 1800s (30 min)
    # keeps connections well under typical LB idle timeouts (usually 60s-1hr).
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800
    redis_max_connections: int = 20

    # General, unauthenticated-request rate limit (spec: production rate
    # limiting) — separate from the auth-specific limits above, which target
    # brute-force/enumeration specifically. This is a coarser per-IP ceiling
    # across the whole API, meant to blunt scripted abuse, not normal usage.
    api_rate_limit_per_minute: int = 300

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_production(self) -> list[str]:
        """Fail-fast checks for values that are fine in dev but unsafe to ship
        to production with — called once at startup (app.main), never
        silently ignored. Returns the list of problems found (empty = OK)
        rather than raising directly, so app.main controls whether an
        exception is worth including detail from (never leak which secret
        was wrong) versus just refusing to start."""
        problems = []
        if self.jwt_secret in ("", "dev-only-insecure-secret"):
            problems.append("JWT_SECRET is unset or using the insecure development default")
        if not self.encryption_key:
            problems.append("ENCRYPTION_KEY is unset")
        if self.frontend_url.startswith("http://"):
            problems.append("FRONTEND_URL uses http:// — production must use https://")
        if not self.sentry_dsn:
            problems.append("SENTRY_DSN is unset — unhandled errors will not be reported to error monitoring")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
