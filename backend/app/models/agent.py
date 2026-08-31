import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.database_connection import DatabaseConnection
    from app.models.workspace import Workspace


class Agent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A private agent installation (spec: Go agent inside the customer's own
    network). The backend never holds this agent's database credentials —
    only a hashed API key identifying the agent itself, verified the same way
    user passwords are (Argon2id via app.core.security.verify_api_key)."""

    __tablename__ = "agents"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    hashed_api_key: Mapped[str] = mapped_column(Text, nullable=False)

    agent_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    postgres_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pg_stat_statements_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workspace: Mapped["Workspace"] = relationship()
    connection: Mapped["DatabaseConnection"] = relationship()


class AgentCommand(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A single unit of work dispatched to a private agent (spec: strict
    operation allowlist, no arbitrary Gemini-generated SQL execution). The
    agent only ever polls for these (outbound-only) — the backend never opens
    a connection to the agent. v1 supports EXPLAIN only: a read-only,
    side-effect-free operation, so there is no mutating command type to gate
    behind an approval flag yet — see README limitations for the CREATE INDEX
    extension this leaves room for, following the same approval pattern
    already used by the direct-connect apply_index flow."""

    __tablename__ = "agent_commands"

    agent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    command_type: Mapped[str] = mapped_column(String(32), nullable=False, default="EXPLAIN")
    sql_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")

    result_plan_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    planning_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    execution_time_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    agent: Mapped["Agent"] = relationship()
