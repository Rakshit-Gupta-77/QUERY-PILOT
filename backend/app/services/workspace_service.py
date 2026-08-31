import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.enums import SubscriptionStatus, WorkspaceRole
from app.models.subscription import Subscription
from app.models.workspace import Workspace
from app.repositories.plan_repository import PlanRepository
from app.repositories.workspace_repository import WorkspaceRepository


def slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return base


class WorkspaceService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.workspaces = WorkspaceRepository(db)
        self.plans = PlanRepository(db)

    async def _unique_slug(self, name: str) -> str:
        base = slugify(name)
        slug = base
        while await self.workspaces.get_by_slug(slug):
            slug = f"{base}-{secrets.token_hex(3)}"
        return slug

    async def create_workspace_with_trial(self, *, name: str, owner_user_id: uuid.UUID) -> Workspace:
        slug = await self._unique_slug(name)
        workspace = await self.workspaces.create(name=name, slug=slug)
        await self.workspaces.add_member(workspace_id=workspace.id, user_id=owner_user_id, role=WorkspaceRole.OWNER)

        trial_plan = await self.plans.get_by_key("trial")
        if trial_plan is None:
            raise RuntimeError("Trial plan is not seeded. Run plan seed migration/script.")

        now = datetime.now(timezone.utc)
        subscription = Subscription(
            workspace_id=workspace.id,
            plan_id=trial_plan.id,
            status=SubscriptionStatus.TRIALING,
            trial_started_at=now,
            trial_ends_at=now + timedelta(days=settings.trial_days),
        )
        self.db.add(subscription)
        await self.db.flush()
        return workspace
