"""Cross-workspace, platform-wide queries — every method here deliberately
has no workspace_id filter, unlike every other repository in the app. This
is the one place that's correct; everywhere else it would be a bug."""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Float, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent import Agent
from app.models.audit import AuditLog, ErrorLog
from app.models.database_connection import DatabaseConnection
from app.models.enums import SubscriptionStatus
from app.models.monitoring import Alert
from app.models.optimization import OptimizationRecommendation
from app.models.plan import Plan
from app.models.subscription import Subscription
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember


class AdminRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def list_users(self, *, limit: int, offset: int, search: str | None = None) -> tuple[list[User], int]:
        query = select(User).order_by(User.created_at.desc())
        count_query = select(func.count(User.id))
        if search:
            pattern = f"%{search}%"
            query = query.where(User.email.ilike(pattern))
            count_query = count_query.where(User.email.ilike(pattern))

        total = (await self.db.execute(count_query)).scalar_one()
        result = await self.db.execute(query.limit(limit).offset(offset))
        return list(result.scalars().all()), total

    async def count_memberships_for_users(self, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not user_ids:
            return {}
        result = await self.db.execute(
            select(WorkspaceMember.user_id, func.count(WorkspaceMember.id))
            .where(WorkspaceMember.user_id.in_(user_ids))
            .group_by(WorkspaceMember.user_id)
        )
        return dict(result.all())

    async def list_workspaces(self, *, limit: int, offset: int) -> tuple[list[Workspace], int]:
        total = (await self.db.execute(select(func.count(Workspace.id)))).scalar_one()
        result = await self.db.execute(
            select(Workspace)
            .options(selectinload(Workspace.subscription).selectinload(Subscription.plan), selectinload(Workspace.members))
            .order_by(Workspace.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), total

    async def subscription_overview(self) -> dict:
        result = await self.db.execute(
            select(Plan.key, Plan.name, Subscription.status, func.count(Subscription.id), func.sum(Plan.price_cents))
            .join(Plan, Plan.id == Subscription.plan_id)
            .group_by(Plan.key, Plan.name, Subscription.status)
        )
        rows = result.all()

        mrr_cents = sum(
            (price_cents or 0) * count
            for _key, _name, sub_status, count, price_cents in rows
            if sub_status == SubscriptionStatus.ACTIVE
        )
        by_plan: dict[str, dict] = {}
        for plan_key, plan_name, sub_status, count, _price_cents in rows:
            entry = by_plan.setdefault(plan_key, {"plan_name": plan_name, "by_status": {}})
            entry["by_status"][sub_status.value] = count

        return {"mrr_cents": mrr_cents, "by_plan": by_plan}

    async def ai_usage_overview(self, *, since: datetime) -> dict:
        result = await self.db.execute(
            select(
                OptimizationRecommendation.model,
                func.count(OptimizationRecommendation.id),
                func.sum(OptimizationRecommendation.input_tokens),
                func.sum(OptimizationRecommendation.output_tokens),
                func.sum(cast(OptimizationRecommendation.estimated_cost_usd, Float)),
            )
            .where(OptimizationRecommendation.created_at >= since)
            .group_by(OptimizationRecommendation.model)
        )
        rows = result.all()
        return {
            "since": since.isoformat(),
            "by_model": [
                {
                    "model": model,
                    "recommendation_count": count,
                    "input_tokens": int(input_tokens or 0),
                    "output_tokens": int(output_tokens or 0),
                    "estimated_cost_usd": round(float(cost or 0.0), 4),
                }
                for model, count, input_tokens, output_tokens, cost in rows
            ],
        }

    async def list_database_connections(self, *, limit: int, offset: int) -> tuple[list[DatabaseConnection], int]:
        total = (await self.db.execute(select(func.count(DatabaseConnection.id)))).scalar_one()
        result = await self.db.execute(
            select(DatabaseConnection)
            .options(selectinload(DatabaseConnection.workspace))
            .order_by(DatabaseConnection.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), total

    async def list_agents(self) -> list[Agent]:
        result = await self.db.execute(
            select(Agent).options(selectinload(Agent.workspace), selectinload(Agent.connection))
        )
        return list(result.scalars().all())

    async def list_alerts(self, *, limit: int, offset: int) -> tuple[list[Alert], int]:
        total = (await self.db.execute(select(func.count(Alert.id)))).scalar_one()
        result = await self.db.execute(
            select(Alert).options(selectinload(Alert.workspace)).order_by(Alert.created_at.desc()).limit(limit).offset(offset)
        )
        return list(result.scalars().all()), total

    async def list_error_logs(self, *, limit: int, offset: int) -> tuple[list[ErrorLog], int]:
        total = (await self.db.execute(select(func.count(ErrorLog.id)))).scalar_one()
        result = await self.db.execute(select(ErrorLog).order_by(ErrorLog.created_at.desc()).limit(limit).offset(offset))
        return list(result.scalars().all()), total

    async def list_audit_logs(self, *, limit: int, offset: int) -> tuple[list[AuditLog], int]:
        total = (await self.db.execute(select(func.count(AuditLog.id)))).scalar_one()
        result = await self.db.execute(
            select(AuditLog)
            .options(selectinload(AuditLog.actor), selectinload(AuditLog.workspace))
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all()), total

    async def system_health(self) -> dict:
        total_users = (await self.db.execute(select(func.count(User.id)))).scalar_one()
        active_users = (await self.db.execute(select(func.count(User.id)).where(User.is_active.is_(True)))).scalar_one()
        total_workspaces = (await self.db.execute(select(func.count(Workspace.id)))).scalar_one()
        active_subscriptions = (
            await self.db.execute(select(func.count(Subscription.id)).where(Subscription.status == SubscriptionStatus.ACTIVE))
        ).scalar_one()
        trialing_subscriptions = (
            await self.db.execute(select(func.count(Subscription.id)).where(Subscription.status == SubscriptionStatus.TRIALING))
        ).scalar_one()
        total_connections = (await self.db.execute(select(func.count(DatabaseConnection.id)))).scalar_one()
        failed_connections = (
            await self.db.execute(select(func.count(DatabaseConnection.id)).where(DatabaseConnection.last_test_status == "FAILED"))
        ).scalar_one()
        total_agents = (await self.db.execute(select(func.count(Agent.id)))).scalar_one()
        unread_alerts = (await self.db.execute(select(func.count(Alert.id)).where(Alert.is_read.is_(False)))).scalar_one()
        recent_errors = (
            await self.db.execute(select(func.count(ErrorLog.id)).where(ErrorLog.created_at >= datetime.now(timezone.utc) - timedelta(hours=24)))
        ).scalar_one()

        return {
            "total_users": total_users,
            "active_users": active_users,
            "total_workspaces": total_workspaces,
            "active_subscriptions": active_subscriptions,
            "trialing_subscriptions": trialing_subscriptions,
            "total_database_connections": total_connections,
            "failed_database_connections": failed_connections,
            "total_agents": total_agents,
            "unread_alerts": unread_alerts,
            "errors_last_24h": recent_errors,
        }
