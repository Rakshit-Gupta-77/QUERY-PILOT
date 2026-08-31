"""A single, deliberately tiny helper for writing audit log entries. Kept
free of any commit() of its own — callers add an entry as part of whatever
transaction they're already committing, so an audit entry and the action it
records always land together or not at all."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog


async def record(
    db: AsyncSession,
    *,
    action: str,
    actor_user_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    context: dict | None = None,
    ip_address: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            context=context or {},
            ip_address=ip_address,
        )
    )
    await db.flush()
