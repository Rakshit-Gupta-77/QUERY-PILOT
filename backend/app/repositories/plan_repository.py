from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.plan import Plan


class PlanRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_key(self, key: str) -> Plan | None:
        result = await self.db.execute(select(Plan).where(Plan.key == key))
        return result.scalar_one_or_none()

    async def list_active(self) -> list[Plan]:
        result = await self.db.execute(select(Plan).where(Plan.is_active.is_(True)))
        return list(result.scalars().all())

    async def get_by_stripe_price_id(self, stripe_price_id: str) -> Plan | None:
        result = await self.db.execute(select(Plan).where(Plan.stripe_price_id == stripe_price_id))
        return result.scalar_one_or_none()
