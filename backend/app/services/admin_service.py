"""Business logic behind the admin dashboard. Every method here assumes the
caller has already been authorized via app.api.deps.require_platform_admin —
this service has no authorization logic of its own, and must never be called
from a non-admin-gated endpoint."""

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.admin_repository import AdminRepository
from app.repositories.user_repository import UserRepository
from app.services import audit_service


class AdminService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = AdminRepository(db)
        self.users = UserRepository(db)

    async def list_users(self, *, limit: int, offset: int, search: str | None):
        users, total = await self.repo.list_users(limit=limit, offset=offset, search=search)
        membership_counts = await self.repo.count_memberships_for_users([u.id for u in users])
        return users, total, membership_counts

    async def suspend_user(self, *, user_id: uuid.UUID, actor: User) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        if user.id == actor.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot suspend your own account")
        user.is_active = False
        await audit_service.record(
            self.db, action="admin.user_suspended", actor_user_id=actor.id, target_type="user", target_id=str(user.id)
        )
        await self.db.commit()
        return user

    async def unsuspend_user(self, *, user_id: uuid.UUID, actor: User) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
        user.is_active = True
        await audit_service.record(
            self.db, action="admin.user_unsuspended", actor_user_id=actor.id, target_type="user", target_id=str(user.id)
        )
        await self.db.commit()
        return user

    async def list_workspaces(self, *, limit: int, offset: int):
        return await self.repo.list_workspaces(limit=limit, offset=offset)

    async def subscription_overview(self) -> dict:
        return await self.repo.subscription_overview()

    async def ai_usage_overview(self, *, days: int) -> dict:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        return await self.repo.ai_usage_overview(since=since)

    async def list_database_connections(self, *, limit: int, offset: int):
        return await self.repo.list_database_connections(limit=limit, offset=offset)

    async def failed_integrations(self) -> dict:
        connections, _ = await self.repo.list_database_connections(limit=1000, offset=0)
        agents = await self.repo.list_agents()
        stale_cutoff = datetime.now(timezone.utc) - timedelta(seconds=120)
        return {
            "failed_connections": [c for c in connections if c.last_test_status == "FAILED"],
            "disconnected_agents": [a for a in agents if a.last_seen_at is None or a.last_seen_at < stale_cutoff],
        }

    async def list_agents(self):
        return await self.repo.list_agents()

    async def list_alerts(self, *, limit: int, offset: int):
        return await self.repo.list_alerts(limit=limit, offset=offset)

    async def list_error_logs(self, *, limit: int, offset: int):
        return await self.repo.list_error_logs(limit=limit, offset=offset)

    async def list_audit_logs(self, *, limit: int, offset: int):
        return await self.repo.list_audit_logs(limit=limit, offset=offset)

    async def system_health(self) -> dict:
        return await self.repo.system_health()
