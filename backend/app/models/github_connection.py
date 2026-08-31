import uuid
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.workspace import Workspace


class GitHubConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A workspace's link to one GitHub App installation. We never store a
    long-lived GitHub token here — installation access tokens are short-lived
    (1 hour) and are always minted on demand from `installation_id` via the
    app's JWT (see app/services/github/app_client.py)."""

    __tablename__ = "github_connections"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    installation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_login: Mapped[str] = mapped_column(String(255), nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), nullable=False)
    connected_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    workspace: Mapped["Workspace"] = relationship()
    connected_by: Mapped["User"] = relationship()
