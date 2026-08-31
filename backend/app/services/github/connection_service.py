import uuid

import jwt as pyjwt
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenType, create_github_install_state_token, decode_token
from app.models.github_connection import GitHubConnection
from app.repositories.github_connection_repository import GitHubConnectionRepository
from app.services.github import app_client
from app.services.github.app_client import GitHubAPIError, GitHubNotConfiguredError


class GitHubConnectionService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = GitHubConnectionRepository(db)

    def build_install_url(self, *, workspace_id: uuid.UUID, user_id: uuid.UUID) -> str:
        state = create_github_install_state_token(str(user_id), str(workspace_id))
        try:
            return app_client.build_install_url(state)
        except GitHubNotConfiguredError as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    async def handle_install_callback(self, *, installation_id: int, state: str) -> GitHubConnection:
        try:
            payload = decode_token(state, TokenType.GITHUB_INSTALL_STATE)
        except pyjwt.PyJWTError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired install link") from exc

        workspace_id = uuid.UUID(payload["workspace_id"])
        user_id = uuid.UUID(payload["sub"])

        try:
            installation = await app_client.get_installation(installation_id)
        except GitHubAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        account = installation.get("account", {})
        connection = await self.repo.upsert(
            workspace_id=workspace_id,
            installation_id=installation_id,
            account_login=account.get("login", "unknown"),
            account_type=account.get("type", "User"),
            connected_by_user_id=user_id,
        )
        await self.db.commit()
        return connection

    async def get_connection(self, workspace_id: uuid.UUID) -> GitHubConnection | None:
        return await self.repo.get_for_workspace(workspace_id)

    async def list_repositories(self, workspace_id: uuid.UUID) -> list[dict]:
        connection = await self._require_connection(workspace_id)
        try:
            token = await app_client.create_installation_token(connection.installation_id)
            repos = await app_client.list_installation_repositories(token)
        except GitHubAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        return [
            {
                "id": r["id"],
                "full_name": r["full_name"],
                "private": r["private"],
                "default_branch": r.get("default_branch", "main"),
            }
            for r in repos
        ]

    async def disconnect(self, workspace_id: uuid.UUID) -> None:
        connection = await self._require_connection(workspace_id)
        try:
            await app_client.uninstall(connection.installation_id)
        except GitHubAPIError:
            pass  # already uninstalled on GitHub's side, or the app lost access — still clear our record
        await self.repo.delete(connection)
        await self.db.commit()

    async def mint_installation_token(self, workspace_id: uuid.UUID) -> str:
        connection = await self._require_connection(workspace_id)
        try:
            return await app_client.create_installation_token(connection.installation_id)
        except GitHubAPIError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    async def _require_connection(self, workspace_id: uuid.UUID) -> GitHubConnection:
        connection = await self.repo.get_for_workspace(workspace_id)
        if connection is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No GitHub connection for this workspace")
        return connection
