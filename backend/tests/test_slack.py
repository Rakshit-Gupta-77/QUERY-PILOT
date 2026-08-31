import uuid
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.security import TokenType, create_slack_oauth_state_token, decode_token
from app.core.security import encrypt_secret
from app.models.slack_connection import SlackConnection

pytestmark = pytest.mark.asyncio

SLACK_CONFIGURED = patch.multiple(settings, slack_client_id="slack-client-id", slack_client_secret="slack-client-secret")


async def _signup_and_login(client: AsyncClient, email: str, workspace_name: str) -> tuple[str, str]:
    await client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": "Sup3rSecret1", "full_name": "Test User", "workspace_name": workspace_name},
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "Sup3rSecret1"})
    token = login.json()["access_token"]
    workspaces = await client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {token}"})
    return token, workspaces.json()[0]["id"]


def _user_id_from_token(token: str) -> str:
    import jwt as pyjwt

    return pyjwt.decode(token, options={"verify_signature": False})["sub"]


async def _create_connection_row(db_session, workspace_id: str, user_id: str) -> None:
    connection = SlackConnection(
        workspace_id=uuid.UUID(workspace_id),
        team_id="T123",
        team_name="Acme Corp",
        bot_user_id="U999",
        encrypted_bot_token=encrypt_secret("xoxb-fake-token"),
        connected_by_user_id=uuid.UUID(user_id),
    )
    db_session.add(connection)
    await db_session.commit()


async def test_connect_requires_slack_configured(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl1@example.com", "SL1 Co")

    with patch.object(settings, "slack_client_id", ""):
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/slack/connect", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 503


async def test_connect_returns_authorize_url_with_valid_state(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl2@example.com", "SL2 Co")

    with SLACK_CONFIGURED:
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/slack/connect", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    url = response.json()["authorize_url"]
    assert url.startswith("https://slack.com/oauth/v2/authorize?")

    query = parse_qs(urlparse(url).query)
    assert query["client_id"][0] == "slack-client-id"
    payload = decode_token(query["state"][0], TokenType.SLACK_OAUTH_STATE)
    assert payload["workspace_id"] == workspace_id


async def test_connect_requires_admin_role(client: AsyncClient):
    owner_token, workspace_id = await _signup_and_login(client, "sl3-owner@example.com", "SL3 Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "sl3-owner@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    dev_token, _ = await _signup_and_login(client, "sl3-dev@example.com", "SL3Dev Co")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": "sl3-dev@example.com", "role": "DEVELOPER"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )

    with SLACK_CONFIGURED:
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/slack/connect", headers={"Authorization": f"Bearer {dev_token}"}
        )
    assert response.status_code == 403


async def test_get_connection_returns_null_when_not_connected(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl4@example.com", "SL4 Co")

    response = await client.get(f"/api/v1/workspaces/{workspace_id}/slack", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json() is None


async def test_oauth_callback_rejects_invalid_state(client: AsyncClient):
    response = await client.get("/api/v1/slack/callback", params={"code": "abc", "state": "not-a-real-token"})
    assert response.status_code == 302
    assert "connected=error" in response.headers["location"]


async def test_oauth_callback_success_creates_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl5@example.com", "SL5 Co")
    user_id = _user_id_from_token(token)
    state = create_slack_oauth_state_token(user_id, workspace_id)

    fake_exchange_result = {
        "access_token": "xoxb-real-fake-token",
        "bot_user_id": "U555",
        "team": {"id": "T555", "name": "Acme Corp"},
    }
    with patch(
        "app.services.slack.connection_service.api_client.exchange_code",
        new=AsyncMock(return_value=fake_exchange_result),
    ):
        response = await client.get(
            "/api/v1/slack/callback", params={"code": "abc123", "state": state}, follow_redirects=False
        )
    assert response.status_code == 302
    assert "connected=success" in response.headers["location"]

    connection = await client.get(f"/api/v1/workspaces/{workspace_id}/slack", headers={"Authorization": f"Bearer {token}"})
    body = connection.json()
    assert body["team_name"] == "Acme Corp"
    assert body["notify_regressions"] is True


async def test_list_channels_requires_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl6@example.com", "SL6 Co")

    response = await client.get(
        f"/api/v1/workspaces/{workspace_id}/slack/channels", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 404


async def test_list_channels_success(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl7@example.com", "SL7 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))

    fake_channels = [{"id": "C1", "name": "general"}, {"id": "C2", "name": "alerts"}]
    with patch(
        "app.services.slack.connection_service.api_client.list_channels", new=AsyncMock(return_value=fake_channels)
    ):
        response = await client.get(
            f"/api/v1/workspaces/{workspace_id}/slack/channels", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 200
    assert response.json() == fake_channels


async def test_update_preferences(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl8@example.com", "SL8 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))

    response = await client.patch(
        f"/api/v1/workspaces/{workspace_id}/slack",
        json={"default_channel_id": "C1", "default_channel_name": "alerts", "notify_connection_failures": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["default_channel_id"] == "C1"
    assert body["default_channel_name"] == "alerts"
    assert body["notify_connection_failures"] is False
    assert body["notify_regressions"] is True  # untouched fields keep their existing value


async def test_send_test_message_requires_channel_configured(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl9@example.com", "SL9 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))

    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/slack/test", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 400


async def test_send_test_message_success(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl10@example.com", "SL10 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/slack",
        json={"default_channel_id": "C1", "default_channel_name": "alerts"},
        headers={"Authorization": f"Bearer {token}"},
    )

    with patch(
        "app.services.slack.connection_service.api_client.post_message", new=AsyncMock(return_value=None)
    ) as mock_post:
        response = await client.post(
            f"/api/v1/workspaces/{workspace_id}/slack/test", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 204
    mock_post.assert_awaited_once()
    assert mock_post.call_args.kwargs["channel_id"] == "C1"


async def test_disconnect_removes_connection(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl11@example.com", "SL11 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))

    with patch(
        "app.services.slack.connection_service.api_client.revoke_token", new=AsyncMock(return_value=None)
    ):
        response = await client.delete(
            f"/api/v1/workspaces/{workspace_id}/slack", headers={"Authorization": f"Bearer {token}"}
        )
    assert response.status_code == 204

    after = await client.get(f"/api/v1/workspaces/{workspace_id}/slack", headers={"Authorization": f"Bearer {token}"})
    assert after.json() is None


async def test_disconnect_requires_connection(client: AsyncClient):
    token, workspace_id = await _signup_and_login(client, "sl12@example.com", "SL12 Co")

    response = await client.delete(f"/api/v1/workspaces/{workspace_id}/slack", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 404


async def test_notify_if_enabled_skips_when_no_channel_configured(client: AsyncClient, db_session):
    from app.services.slack.notification_service import notify_if_enabled

    token, workspace_id = await _signup_and_login(client, "sl13@example.com", "SL13 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))

    with patch("app.services.slack.notification_service.api_client.post_message", new=AsyncMock()) as mock_post:
        await notify_if_enabled(
            db_session, workspace_id=uuid.UUID(workspace_id), alert_type="REGRESSION", title="t", message="m"
        )
    mock_post.assert_not_awaited()


async def test_notify_if_enabled_skips_when_preference_disabled(client: AsyncClient, db_session):
    from app.services.slack.notification_service import notify_if_enabled

    token, workspace_id = await _signup_and_login(client, "sl14@example.com", "SL14 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/slack",
        json={"default_channel_id": "C1", "default_channel_name": "alerts", "notify_regressions": False},
        headers={"Authorization": f"Bearer {token}"},
    )

    with patch("app.services.slack.notification_service.api_client.post_message", new=AsyncMock()) as mock_post:
        await notify_if_enabled(
            db_session, workspace_id=uuid.UUID(workspace_id), alert_type="REGRESSION", title="t", message="m"
        )
    mock_post.assert_not_awaited()


async def test_notify_if_enabled_sends_when_configured_and_enabled(client: AsyncClient, db_session):
    from app.services.slack.notification_service import notify_if_enabled

    token, workspace_id = await _signup_and_login(client, "sl15@example.com", "SL15 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/slack",
        json={"default_channel_id": "C1", "default_channel_name": "alerts"},
        headers={"Authorization": f"Bearer {token}"},
    )

    with patch("app.services.slack.notification_service.api_client.post_message", new=AsyncMock()) as mock_post:
        await notify_if_enabled(
            db_session,
            workspace_id=uuid.UUID(workspace_id),
            alert_type="REGRESSION",
            title="Perf regression",
            message="got slower",
        )
    mock_post.assert_awaited_once()
    assert mock_post.call_args.kwargs["channel_id"] == "C1"
    assert "Perf regression" in mock_post.call_args.kwargs["text"]


async def test_monitoring_alert_triggers_slack_notification(client: AsyncClient, db_session):
    token, workspace_id = await _signup_and_login(client, "sl16@example.com", "SL16 Co")
    await _create_connection_row(db_session, workspace_id, _user_id_from_token(token))
    await client.patch(
        f"/api/v1/workspaces/{workspace_id}/slack",
        json={"default_channel_id": "C1", "default_channel_name": "alerts"},
        headers={"Authorization": f"Bearer {token}"},
    )

    from app.services.monitoring_service import MonitoringService

    with patch("app.services.slack.notification_service.api_client.post_message", new=AsyncMock()) as mock_post:
        await MonitoringService(db_session)._create_alert(
            workspace_id=uuid.UUID(workspace_id),
            connection_id=None,
            alert_type="REGRESSION",
            severity="MEDIUM",
            title="Perf regression",
            message="a query got slower",
            notify_email=None,
        )
    mock_post.assert_awaited_once()
