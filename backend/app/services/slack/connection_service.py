import uuid
from urllib.parse import urlencode

import jwt as pyjwt
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import TokenType, create_slack_oauth_state_token, decode_token, decrypt_secret, encrypt_secret
from app.models.slack_connection import SlackConnection
from app.repositories.slack_connection_repository import SlackConnectionRepository
from app.services.slack import api_client
from app.services.slack.api_client import SlackAPIError, SlackNotConfiguredError

_SCOPES = "chat:write,chat:write.public,channels:read,groups:read"


def _redirect_uri() -> str:
    return f"{settings.backend_url}/api/v1/slack/callback"


class SlackConnectionService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = SlackConnectionRepository(db)

    def build_authorize_url(self, *, workspace_id: uuid.UUID, user_id: uuid.UUID) -> str:
        if not (settings.slack_client_id and settings.slack_client_secret):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Slack integration is not configured for this deployment.",
            )
        state = create_slack_oauth_state_token(str(user_id), str(workspace_id))
        params = {
            "client_id": settings.slack_client_id,
            "scope": _SCOPES,
            "redirect_uri": _redirect_uri(),
            "state": state,
        }
        return f"https://slack.com/oauth/v2/authorize?{urlencode(params)}"

    async def handle_oauth_callback(self, *, code: str, state: str) -> SlackConnection:
        try:
            payload = decode_token(state, TokenType.SLACK_OAUTH_STATE)
        except pyjwt.PyJWTError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired Slack link") from exc

        workspace_id = uuid.UUID(payload["workspace_id"])
        user_id = uuid.UUID(payload["sub"])

        try:
            result = await api_client.exchange_code(
                client_id=settings.slack_client_id,
                client_secret=settings.slack_client_secret,
                code=code,
                redirect_uri=_redirect_uri(),
            )
        except (SlackNotConfiguredError, SlackAPIError) as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        team = result.get("team", {})
        connection = await self.repo.upsert(
            workspace_id=workspace_id,
            team_id=team.get("id", "unknown"),
            team_name=team.get("name", "unknown"),
            bot_user_id=result.get("bot_user_id", ""),
            encrypted_bot_token=encrypt_secret(result["access_token"]),
            connected_by_user_id=user_id,
        )
        await self.db.commit()
        return connection

    async def get_connection(self, workspace_id: uuid.UUID) -> SlackConnection | None:
        return await self.repo.get_for_workspace(workspace_id)

    async def list_channels(self, workspace_id: uuid.UUID) -> list[dict]:
        connection = await self._require_connection(workspace_id)
        token = decrypt_secret(connection.encrypted_bot_token)
        try:
            channels = await api_client.list_channels(token)
        except SlackAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
        return [{"id": c["id"], "name": c["name"]} for c in channels]

    async def update_preferences(
        self,
        workspace_id: uuid.UUID,
        *,
        default_channel_id: str | None,
        default_channel_name: str | None,
        notify_regressions: bool | None,
        notify_connection_failures: bool | None,
        notify_payment_failed: bool | None,
    ) -> SlackConnection:
        connection = await self._require_connection(workspace_id)
        if default_channel_id is not None:
            connection.default_channel_id = default_channel_id
            connection.default_channel_name = default_channel_name
        if notify_regressions is not None:
            connection.notify_regressions = notify_regressions
        if notify_connection_failures is not None:
            connection.notify_connection_failures = notify_connection_failures
        if notify_payment_failed is not None:
            connection.notify_payment_failed = notify_payment_failed
        await self.db.commit()
        return connection

    async def send_test_message(self, workspace_id: uuid.UUID) -> None:
        connection = await self._require_connection(workspace_id)
        if not connection.default_channel_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a notification channel first.")
        token = decrypt_secret(connection.encrypted_bot_token)
        try:
            await api_client.post_message(
                token, channel_id=connection.default_channel_id, text="QueryPilot is connected and ready to send alerts here."
            )
        except SlackAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    async def disconnect(self, workspace_id: uuid.UUID) -> None:
        connection = await self._require_connection(workspace_id)
        try:
            token = decrypt_secret(connection.encrypted_bot_token)
            await api_client.revoke_token(token)
        except SlackAPIError:
            pass  # token may already be invalid/revoked on Slack's side — still clear our record
        await self.repo.delete(connection)
        await self.db.commit()

    async def _require_connection(self, workspace_id: uuid.UUID) -> SlackConnection:
        connection = await self.repo.get_for_workspace(workspace_id)
        if connection is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No Slack connection for this workspace")
        return connection
