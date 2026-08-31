from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_event import ProcessedWebhookEvent


class BillingEventRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def already_processed(self, event_id: str) -> bool:
        return await self.db.get(ProcessedWebhookEvent, event_id) is not None

    async def mark_processed(self, *, event_id: str, event_type: str) -> None:
        self.db.add(ProcessedWebhookEvent(id=event_id, event_type=event_type))
        await self.db.flush()
