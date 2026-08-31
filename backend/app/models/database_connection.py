import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ConnectionTestStatus, SSLMode
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.workspace import Workspace


class DatabaseConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A customer PostgreSQL database QueryPilot has been given read access to.

    We only ever store connection metadata + an encrypted password here — never
    a copy of the customer's actual data. See app/core/security.py for the
    Fernet-based encryption used for `encrypted_password`.
    """

    __tablename__ = "database_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False, default=5432)
    database_name: Mapped[str] = mapped_column(String(255), nullable=False)
    username: Mapped[str] = mapped_column(String(255), nullable=False)
    encrypted_password: Mapped[str] = mapped_column(Text, nullable=False)
    ssl_mode: Mapped[SSLMode] = mapped_column(Enum(SSLMode, name="ssl_mode"), nullable=False, default=SSLMode.PREFER)

    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[ConnectionTestStatus] = mapped_column(
        Enum(ConnectionTestStatus, name="connection_test_status"),
        nullable=False,
        default=ConnectionTestStatus.NEVER_TESTED,
    )
    last_test_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    postgres_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pg_stat_statements_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # "DIRECT" (default): the backend connects to this database itself using
    # encrypted_password. "AGENT": credentials never leave the customer's
    # environment — a private Go agent connects locally and reports collected
    # data over an outbound-only channel (see app/models/agent.py). Agent-mode
    # rows still populate encrypted_password with an encrypted empty string
    # (never decrypted/used) purely to satisfy the NOT NULL constraint without
    # a schema change.
    connection_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="DIRECT")

    workspace: Mapped["Workspace"] = relationship()
    tables: Mapped[list["DiscoveredTable"]] = relationship(back_populates="connection", cascade="all, delete-orphan")


class DiscoveredTable(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "discovered_tables"
    __table_args__ = (UniqueConstraint("connection_id", "schema_name", "table_name", name="uq_discovered_table"),)

    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    schema_name: Mapped[str] = mapped_column(String(255), nullable=False)
    table_name: Mapped[str] = mapped_column(String(255), nullable=False)
    approximate_row_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    connection: Mapped["DatabaseConnection"] = relationship(back_populates="tables")
    columns: Mapped[list["DiscoveredColumn"]] = relationship(back_populates="table", cascade="all, delete-orphan")
    indexes: Mapped[list["DiscoveredIndex"]] = relationship(back_populates="table", cascade="all, delete-orphan")
    foreign_keys: Mapped[list["DiscoveredForeignKey"]] = relationship(
        back_populates="table", cascade="all, delete-orphan"
    )


class DiscoveredColumn(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "discovered_columns"

    table_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovered_tables.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    data_type: Mapped[str] = mapped_column(String(255), nullable=False)
    is_nullable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_primary_key: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ordinal_position: Mapped[int] = mapped_column(Integer, nullable=False)

    table: Mapped["DiscoveredTable"] = relationship(back_populates="columns")


class DiscoveredIndex(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "discovered_indexes"

    table_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovered_tables.id", ondelete="CASCADE"), nullable=False, index=True
    )
    index_name: Mapped[str] = mapped_column(String(255), nullable=False)
    index_definition: Mapped[str] = mapped_column(Text, nullable=False)
    is_unique: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    table: Mapped["DiscoveredTable"] = relationship(back_populates="indexes")


class DiscoveredForeignKey(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "discovered_foreign_keys"

    table_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("discovered_tables.id", ondelete="CASCADE"), nullable=False, index=True
    )
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    references_schema: Mapped[str] = mapped_column(String(255), nullable=False)
    references_table: Mapped[str] = mapped_column(String(255), nullable=False)
    references_column: Mapped[str] = mapped_column(String(255), nullable=False)

    table: Mapped["DiscoveredTable"] = relationship(back_populates="foreign_keys")
