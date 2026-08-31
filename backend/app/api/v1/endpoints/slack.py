import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.core.config import settings
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.schemas.slack import (
    SlackAuthorizeUrlResponse,
    SlackChannelResponse,
    SlackConnectionResponse,
    UpdateSlackPreferencesRequest,
)
from app.services.slack.connection_service import SlackConnectionService

router = APIRouter(prefix="/workspaces/{workspace_id}/slack", tags=["slack"])
callback_router = APIRouter(prefix="/slack", tags=["slack"])


@router.get("/connect", response_model=SlackAuthorizeUrlResponse)
async def get_authorize_url(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    url = SlackConnectionService(db).build_authorize_url(workspace_id=workspace_id, user_id=user.id)
    return SlackAuthorizeUrlResponse(authorize_url=url)


@router.get("", response_model=SlackConnectionResponse | None)
async def get_connection(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    return await SlackConnectionService(db).get_connection(workspace_id)


@router.get("/channels", response_model=list[SlackChannelResponse])
async def list_channels(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await SlackConnectionService(db).list_channels(workspace_id)


@router.patch("", response_model=SlackConnectionResponse)
async def update_preferences(
    workspace_id: uuid.UUID,
    payload: UpdateSlackPreferencesRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await SlackConnectionService(db).update_preferences(
        workspace_id,
        default_channel_id=payload.default_channel_id,
        default_channel_name=payload.default_channel_name,
        notify_regressions=payload.notify_regressions,
        notify_connection_failures=payload.notify_connection_failures,
        notify_payment_failed=payload.notify_payment_failed,
    )


@router.post("/test", status_code=status.HTTP_204_NO_CONTENT)
async def send_test_message(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    await SlackConnectionService(db).send_test_message(workspace_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    await SlackConnectionService(db).disconnect(workspace_id)


@callback_router.get("/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: AsyncSession = Depends(get_db),
):
    try:
        await SlackConnectionService(db).handle_oauth_callback(code=code, state=state)
    except HTTPException as exc:
        return RedirectResponse(
            url=f"{settings.frontend_url}/dashboard/slack?connected=error&message={quote(str(exc.detail))}",
            status_code=status.HTTP_302_FOUND,
        )
    return RedirectResponse(url=f"{settings.frontend_url}/dashboard/slack?connected=success", status_code=status.HTTP_302_FOUND)
