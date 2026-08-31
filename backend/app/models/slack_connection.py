import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.workspace import Workspace


class SlackConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A workspace's Slack app installation. Unlike GitHub's short-lived
    installation tokens, Slack bot tokens don't expire, so this one IS stored
    at rest — encrypted with the same Fernet scheme used for customer database
    passwords (app/core/security.py::encrypt_secret)."""

    __tablename__ = "slack_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    team_id: Mapped[str] = mapped_column(String(32), nullable=False)
    team_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bot_user_id: Mapped[str] = mapped_column(String(32), nullable=False)
    encrypted_bot_token: Mapped[str] = mapped_column(Text, nullable=False)

    default_channel_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    default_channel_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    notify_regressions: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_connection_failures: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notify_payment_failed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    connected_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    workspace: Mapped["Workspace"] = relationship()
    connected_by: Mapped["User"] = relationship()
