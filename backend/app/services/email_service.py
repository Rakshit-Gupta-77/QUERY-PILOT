import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)


class EmailService:
    """Thin wrapper around Resend. Falls back to structured logging when no API key is
    configured (local dev) so the rest of the app never has to special-case that."""

    def __init__(self) -> None:
        self._client = None
        if settings.resend_api_key:
            import resend

            resend.api_key = settings.resend_api_key
            self._client = resend

    def _send(self, *, to: str, subject: str, html: str) -> None:
        if not self._client:
            logger.info("email.suppressed_no_api_key", to=to, subject=subject)
            return
        self._client.Emails.send(
            {
                "from": settings.email_from,
                "to": [to],
                "subject": subject,
                "html": html,
            }
        )

    def send_verification_email(self, *, to: str, token: str) -> None:
        link = f"{settings.frontend_url}/verify-email?token={token}"
        self._send(
            to=to,
            subject="Verify your QueryPilot email",
            html=f"<p>Welcome to QueryPilot. Verify your email by clicking below:</p><p><a href='{link}'>Verify email</a></p>",
        )

    def send_password_reset_email(self, *, to: str, token: str) -> None:
        link = f"{settings.frontend_url}/reset-password?token={token}"
        self._send(
            to=to,
            subject="Reset your QueryPilot password",
            html=f"<p>Reset your password by clicking below. This link expires in 1 hour.</p><p><a href='{link}'>Reset password</a></p>",
        )

    def send_welcome_email(self, *, to: str, full_name: str | None) -> None:
        name = full_name or "there"
        self._send(
            to=to,
            subject="Welcome to QueryPilot",
            html=f"<p>Hi {name}, your 14-day free trial has started. Connect your first PostgreSQL database to get going.</p>",
        )

    def send_trial_ending_email(self, *, to: str, days_left: int) -> None:
        self._send(
            to=to,
            subject=f"Your QueryPilot trial ends in {days_left} days",
            html=f"<p>Your trial ends in {days_left} days. Upgrade to keep monitoring your databases.</p>",
        )

    def send_critical_alert_email(self, *, to: str, title: str, message: str) -> None:
        self._send(
            to=to,
            subject=f"QueryPilot alert: {title}",
            html=f"<p><strong>{title}</strong></p><p>{message}</p>",
        )


email_service = EmailService()
