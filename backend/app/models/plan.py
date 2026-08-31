from sqlalchemy import JSON, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Plan(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Configurable plan definitions. Business logic reads limits from here, not hard-coded."""

    __tablename__ = "plans"

    key: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stripe_price_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    database_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    analysis_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    ai_optimization_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    history_retention_days: Mapped[int] = mapped_column(Integer, nullable=False)
    team_member_limit: Mapped[int] = mapped_column(Integer, nullable=False)

    private_agent_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    features: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
