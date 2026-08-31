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
from app.schemas.github import (
    FileReviewResponse,
    GitHubConnectionResponse,
    InstallUrlResponse,
    RepositoryResponse,
    ReviewRepositoryRequest,
    StaticFindingResponse,
)
from app.services.github import repo_review_service
from app.services.github.connection_service import GitHubConnectionService

router = APIRouter(prefix="/workspaces/{workspace_id}/github", tags=["github"])
callback_router = APIRouter(prefix="/github", tags=["github"])


@router.get("/connect", response_model=InstallUrlResponse)
async def get_install_url(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    url = GitHubConnectionService(db).build_install_url(workspace_id=workspace_id, user_id=user.id)
    return InstallUrlResponse(install_url=url)


@router.get("", response_model=GitHubConnectionResponse | None)
async def get_connection(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    connection = await GitHubConnectionService(db).get_connection(workspace_id)
    return connection


@router.get("/repositories", response_model=list[RepositoryResponse])
async def list_repositories(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    return await GitHubConnectionService(db).list_repositories(workspace_id)


@router.post("/repositories/review", response_model=list[FileReviewResponse])
async def review_repository(
    workspace_id: uuid.UUID,
    payload: ReviewRepositoryRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    service = GitHubConnectionService(db)
    token = await service.mint_installation_token(workspace_id)

    ref = payload.ref
    if ref is None:
        repos = await service.list_repositories(workspace_id)
        match = next((r for r in repos if r["full_name"] == f"{payload.owner}/{payload.repo}"), None)
        if match is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not accessible to this installation")
        ref = match["default_branch"]

    reviews = await repo_review_service.review_repository(token, owner=payload.owner, repo=payload.repo, ref=ref)
    return [
        FileReviewResponse(
            path=review.path,
            findings=[StaticFindingResponse(**f.__dict__) for f in review.findings],
            ai_summary=review.ai_summary,
            ai_suggestions=review.ai_suggestions,
        )
        for review in reviews
    ]


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    await GitHubConnectionService(db).disconnect(workspace_id)


@callback_router.get("/callback")
async def install_callback(
    installation_id: int = Query(...),
    state: str = Query(...),
    setup_action: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    try:
        await GitHubConnectionService(db).handle_install_callback(installation_id=installation_id, state=state)
    except HTTPException as exc:
        return RedirectResponse(
            url=f"{settings.frontend_url}/dashboard/github?connected=error&message={quote(str(exc.detail))}",
            status_code=status.HTTP_302_FOUND,
        )
    return RedirectResponse(url=f"{settings.frontend_url}/dashboard/github?connected=success", status_code=status.HTTP_302_FOUND)
