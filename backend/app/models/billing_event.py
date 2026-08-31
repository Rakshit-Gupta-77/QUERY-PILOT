from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ProcessedWebhookEvent(Base):
    """Records every Stripe webhook event id we've already applied, so a
    retried delivery (Stripe retries on non-2xx, and can also just double-send)
    never mutates a subscription twice."""

    __tablename__ = "processed_webhook_events"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)  # Stripe event id, e.g. "evt_..."
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
