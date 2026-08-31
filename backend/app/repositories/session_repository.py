import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.session import UserSession


class SessionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self, *, user_id: uuid.UUID, refresh_token_jti: str, expires_at: datetime,
        user_agent: str | None, ip_address: str | None,
    ) -> UserSession:
        session = UserSession(
            user_id=user_id,
            refresh_token_jti=refresh_token_jti,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.db.add(session)
        await self.db.flush()
        return session

    async def get_by_jti(self, jti: str) -> UserSession | None:
        result = await self.db.execute(select(UserSession).where(UserSession.refresh_token_jti == jti))
        return result.scalar_one_or_none()

    async def revoke(self, session: UserSession) -> None:
        from datetime import timezone

        session.revoked_at = datetime.now(timezone.utc)
        await self.db.flush()

    async def revoke_all_for_user(self, user_id: uuid.UUID) -> None:
        from datetime import timezone

        result = await self.db.execute(
            select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        )
        now = datetime.now(timezone.utc)
        for session in result.scalars().all():
            session.revoked_at = now
        await self.db.flush()
