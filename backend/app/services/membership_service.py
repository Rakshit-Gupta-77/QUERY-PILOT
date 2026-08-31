import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import WorkspaceRole
from app.models.workspace import WorkspaceMember
from app.repositories.user_repository import UserRepository
from app.repositories.workspace_repository import WorkspaceRepository
from app.services import audit_service


class MembershipService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.workspaces = WorkspaceRepository(db)
        self.users = UserRepository(db)

    async def invite_existing_user(
        self, *, workspace_id: uuid.UUID, email: str, role: WorkspaceRole, actor_user_id: uuid.UUID
    ) -> WorkspaceMember:
        user = await self.users.get_by_email(email)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No QueryPilot account found for this email. They must sign up before being added.",
            )
        existing = await self.workspaces.get_membership(workspace_id=workspace_id, user_id=user.id)
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a member of this workspace")
        member = await self.workspaces.add_member(workspace_id=workspace_id, user_id=user.id, role=role)
        await audit_service.record(
            self.db,
            action="member.invited",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="user",
            target_id=str(user.id),
            context={"role": role.value},
        )
        await self.db.commit()
        return member

    async def _count_owners(self, workspace_id: uuid.UUID) -> int:
        members = await self.workspaces.list_members(workspace_id)
        return sum(1 for m in members if m.role == WorkspaceRole.OWNER)

    async def update_role(
        self, *, workspace_id: uuid.UUID, member_id: uuid.UUID, role: WorkspaceRole, actor_user_id: uuid.UUID
    ) -> WorkspaceMember:
        from sqlalchemy import select
        from sqlalchemy.orm import selectinload

        result = await self.db.execute(
            select(WorkspaceMember).where(WorkspaceMember.id == member_id).options(selectinload(WorkspaceMember.user))
        )
        member = result.scalar_one_or_none()
        if member is None or member.workspace_id != workspace_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        if member.role == WorkspaceRole.OWNER and role != WorkspaceRole.OWNER and await self._count_owners(workspace_id) <= 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A workspace must keep at least one owner")
        previous_role = member.role
        member.role = role
        await audit_service.record(
            self.db,
            action="member.role_changed",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="user",
            target_id=str(member.user_id),
            context={"from": previous_role.value, "to": role.value},
        )
        await self.db.commit()
        return member

    async def remove_member(self, *, workspace_id: uuid.UUID, member_id: uuid.UUID, actor_user_id: uuid.UUID) -> None:
        member = await self.db.get(WorkspaceMember, member_id)
        if member is None or member.workspace_id != workspace_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
        if member.role == WorkspaceRole.OWNER and await self._count_owners(workspace_id) <= 1:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A workspace must keep at least one owner")
        removed_user_id = member.user_id
        await self.db.delete(member)
        await audit_service.record(
            self.db,
            action="member.removed",
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type="user",
            target_id=str(removed_user_id),
        )
        await self.db.commit()
