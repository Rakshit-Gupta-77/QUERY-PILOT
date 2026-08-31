"""Delivers alerts to a workspace's configured Slack channel, if connected
and enabled for that alert type. Called from the single shared alert-creation
path (app.services.monitoring_service.MonitoringService._create_alert), so it
inherits that path's existing no-duplicate-spam guarantee (an alert is only
created on a real state transition, never on every check) for free — this
module adds no additional dedup logic of its own."""

import structlog

from app.core.security import decrypt_secret
from app.repositories.slack_connection_repository import SlackConnectionRepository
from app.services.slack import api_client
from app.services.slack.api_client import SlackAPIError

logger = structlog.get_logger(__name__)

_PREFERENCE_BY_ALERT_TYPE = {
    "REGRESSION": "notify_regressions",
    "CONNECTION_FAILURE": "notify_connection_failures",
    "PAYMENT_FAILED": "notify_payment_failed",
}


async def notify_if_enabled(db, *, workspace_id, alert_type: str, title: str, message: str) -> None:
    connection = await SlackConnectionRepository(db).get_for_workspace(workspace_id)
    if connection is None or not connection.default_channel_id:
        return

    preference_field = _PREFERENCE_BY_ALERT_TYPE.get(alert_type)
    if preference_field is not None and not getattr(connection, preference_field):
        return

    token = decrypt_secret(connection.encrypted_bot_token)
    try:
        await api_client.post_message(token, channel_id=connection.default_channel_id, text=f"*{title}*\n{message}")
    except SlackAPIError as exc:
        # Slack delivery is best-effort — the alert itself is already persisted in-app;
        # a bad/stale token shouldn't block that.
        logger.warning("slack.notify_failed", workspace_id=str(workspace_id), alert_type=alert_type, error=str(exc))
