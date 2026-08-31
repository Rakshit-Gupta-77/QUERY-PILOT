import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_workspace_membership, require_role
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.workspace import (
    InviteMemberRequest,
    UpdateMemberRoleRequest,
    WorkspaceMemberResponse,
    WorkspaceResponse,
)
from app.services.membership_service import MembershipService
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.get("", response_model=list[WorkspaceResponse])
async def list_my_workspaces(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select

    from app.models.subscription import Subscription
    from app.models.workspace import Workspace

    memberships = await WorkspaceRepository(db).list_for_user(user.id)
    responses = []
    for m in memberships:
        result = await db.execute(
            select(Workspace).where(Workspace.id == m.workspace_id).options(
                selectinload(Workspace.subscription).selectinload(Subscription.plan)
            )
        )
        workspace = result.scalar_one()
        responses.append(
            WorkspaceResponse(
                id=workspace.id,
                name=workspace.name,
                slug=workspace.slug,
                role=m.role,
                subscription=workspace.subscription,
            )
        )
    return responses


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(name: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    service = WorkspaceService(db)
    workspace = await service.create_workspace_with_trial(name=name, owner_user_id=user.id)
    await db.commit()
    return WorkspaceResponse(id=workspace.id, name=workspace.name, slug=workspace.slug, role=WorkspaceRole.OWNER, subscription=None)


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
async def list_members(
    workspace_id: uuid.UUID,
    membership: WorkspaceMember = Depends(get_workspace_membership),
    db: AsyncSession = Depends(get_db),
):
    members = await WorkspaceRepository(db).list_members(workspace_id)
    return [
        WorkspaceMemberResponse(id=m.id, user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role=m.role)
        for m in members
    ]


@router.post("/{workspace_id}/members", response_model=WorkspaceMemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    workspace_id: uuid.UUID,
    payload: InviteMemberRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    member = await MembershipService(db).invite_existing_user(
        workspace_id=workspace_id, email=payload.email, role=payload.role, actor_user_id=membership.user_id
    )
    return WorkspaceMemberResponse(id=member.id, user_id=member.user_id, email=payload.email, full_name=None, role=member.role)


@router.patch("/{workspace_id}/members/{member_id}", response_model=WorkspaceMemberResponse)
async def update_member_role(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: UpdateMemberRoleRequest,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    member = await MembershipService(db).update_role(
        workspace_id=workspace_id, member_id=member_id, role=payload.role, actor_user_id=membership.user_id
    )
    return WorkspaceMemberResponse(
        id=member.id, user_id=member.user_id, email=member.user.email, full_name=member.user.full_name, role=member.role
    )


@router.delete("/{workspace_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    membership: WorkspaceMember = Depends(require_role(WorkspaceRole.ADMIN)),
    db: AsyncSession = Depends(get_db),
):
    await MembershipService(db).remove_member(workspace_id=workspace_id, member_id=member_id, actor_user_id=membership.user_id)
