import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.models.enums import WorkspaceRole
from app.models.subscription import Subscription
from app.models.workspace import Workspace, WorkspaceMember


class WorkspaceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, *, name: str, slug: str) -> Workspace:
        workspace = Workspace(name=name, slug=slug)
        self.db.add(workspace)
        await self.db.flush()
        return workspace

    async def add_member(self, *, workspace_id: uuid.UUID, user_id: uuid.UUID, role: WorkspaceRole) -> WorkspaceMember:
        member = WorkspaceMember(workspace_id=workspace_id, user_id=user_id, role=role)
        self.db.add(member)
        await self.db.flush()
        return member

    async def get_by_id(self, workspace_id: uuid.UUID) -> Workspace | None:
        return await self.db.get(Workspace, workspace_id)

    async def get_by_slug(self, slug: str) -> Workspace | None:
        result = await self.db.execute(select(Workspace).where(Workspace.slug == slug))
        return result.scalar_one_or_none()

    async def get_membership(self, *, workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceMember | None:
        result = await self.db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id
            )
        )
        return result.scalar_one_or_none()

    async def list_for_user(self, user_id: uuid.UUID) -> list[WorkspaceMember]:
        result = await self.db.execute(
            select(WorkspaceMember)
            .where(WorkspaceMember.user_id == user_id)
            .options(joinedload(WorkspaceMember.workspace))
        )
        return list(result.scalars().all())

    async def list_members(self, workspace_id: uuid.UUID) -> list[WorkspaceMember]:
        result = await self.db.execute(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .options(joinedload(WorkspaceMember.user))
        )
        return list(result.scalars().all())

    async def get_owner_email(self, workspace_id: uuid.UUID) -> str | None:
        result = await self.db.execute(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.role == WorkspaceRole.OWNER)
            .options(joinedload(WorkspaceMember.user))
            .limit(1)
        )
        member = result.scalar_one_or_none()
        return member.user.email if member else None

    async def get_subscription(self, workspace_id: uuid.UUID) -> Subscription | None:
        result = await self.db.execute(
            select(Subscription)
            .where(Subscription.workspace_id == workspace_id)
            .options(selectinload(Subscription.plan))
        )
        return result.scalar_one_or_none()

    async def get_subscription_by_stripe_subscription_id(self, stripe_subscription_id: str) -> Subscription | None:
        result = await self.db.execute(
            select(Subscription)
            .where(Subscription.stripe_subscription_id == stripe_subscription_id)
            .options(selectinload(Subscription.plan))
        )
        return result.scalar_one_or_none()

    async def get_subscription_by_stripe_customer_id(self, stripe_customer_id: str) -> Subscription | None:
        result = await self.db.execute(
            select(Subscription)
            .where(Subscription.stripe_customer_id == stripe_customer_id)
            .options(selectinload(Subscription.plan))
        )
        return result.scalar_one_or_none()
