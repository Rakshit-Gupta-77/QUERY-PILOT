import uuid
from datetime import datetime, timezone

import jwt
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    TokenType,
    create_access_token,
    create_email_verification_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.services import audit_service
from app.services.email_service import email_service
from app.services.workspace_service import WorkspaceService


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    async def signup(self, *, email: str, password: str, full_name: str | None, workspace_name: str) -> User:
        existing = await self.users.get_by_email(email)
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

        user = await self.users.create(email=email, password_hash=hash_password(password), full_name=full_name)

        workspace_service = WorkspaceService(self.db)
        await workspace_service.create_workspace_with_trial(name=workspace_name, owner_user_id=user.id)

        await audit_service.record(self.db, action="user.signup", actor_user_id=user.id, target_type="user", target_id=str(user.id))
        await self.db.commit()

        token = create_email_verification_token(str(user.id))
        email_service.send_verification_email(to=user.email, token=token)
        email_service.send_welcome_email(to=user.email, full_name=user.full_name)

        return user

    async def authenticate(self, *, email: str, password: str) -> User:
        user = await self.users.get_by_email(email)
        if not user or not verify_password(password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account has been deactivated")
        return user

    async def issue_tokens(self, user: User, *, user_agent: str | None, ip_address: str | None) -> tuple[str, str]:
        access_token = create_access_token(str(user.id))
        refresh_token = create_refresh_token(str(user.id))
        payload = decode_token(refresh_token, TokenType.REFRESH)
        await self.sessions.create(
            user_id=user.id,
            refresh_token_jti=payload["jti"],
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            user_agent=user_agent,
            ip_address=ip_address,
        )
        user.last_login_at = datetime.now(timezone.utc)
        await self.db.commit()
        return access_token, refresh_token

    async def login(self, *, email: str, password: str, user_agent: str | None, ip_address: str | None) -> tuple[str, str]:
        user = await self.authenticate(email=email, password=password)
        tokens = await self.issue_tokens(user, user_agent=user_agent, ip_address=ip_address)
        await audit_service.record(
            self.db, action="user.login", actor_user_id=user.id, target_type="user", target_id=str(user.id), ip_address=ip_address
        )
        await self.db.commit()
        return tokens

    async def refresh(self, *, refresh_token: str, user_agent: str | None, ip_address: str | None) -> tuple[str, str]:
        try:
            payload = decode_token(refresh_token, TokenType.REFRESH)
        except jwt.PyJWTError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token")

        session = await self.sessions.get_by_jti(payload["jti"])
        if session is None or session.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked")

        user = await self.users.get_by_id(uuid.UUID(payload["sub"]))
        if user is None or not user.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")

        await self.sessions.revoke(session)
        return await self.issue_tokens(user, user_agent=user_agent, ip_address=ip_address)

    async def logout(self, *, refresh_token: str) -> None:
        try:
            payload = decode_token(refresh_token, TokenType.REFRESH)
        except jwt.PyJWTError:
            return
        session = await self.sessions.get_by_jti(payload["jti"])
        if session:
            await self.sessions.revoke(session)
            await audit_service.record(
                self.db, action="user.logout", actor_user_id=session.user_id, target_type="user", target_id=str(session.user_id)
            )
            await self.db.commit()

    async def verify_email(self, *, token: str) -> User:
        try:
            payload = decode_token(token, TokenType.EMAIL_VERIFICATION)
        except jwt.PyJWTError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired verification link")
        user = await self.users.get_by_id(uuid.UUID(payload["sub"]))
        if user is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification link")
        user.email_verified = True
        await self.db.commit()
        return user

    async def request_password_reset(self, *, email: str) -> None:
        user = await self.users.get_by_email(email)
        if user is None:
            # Do not reveal whether the account exists.
            return
        token = create_password_reset_token(str(user.id))
        email_service.send_password_reset_email(to=user.email, token=token)
        await audit_service.record(
            self.db, action="user.password_reset_requested", actor_user_id=user.id, target_type="user", target_id=str(user.id)
        )
        await self.db.commit()

    async def reset_password(self, *, token: str, new_password: str) -> None:
        try:
            payload = decode_token(token, TokenType.PASSWORD_RESET)
        except jwt.PyJWTError:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset link")
        user = await self.users.get_by_id(uuid.UUID(payload["sub"]))
        if user is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset link")
        user.password_hash = hash_password(new_password)
        await self.sessions.revoke_all_for_user(user.id)
        await audit_service.record(
            self.db, action="user.password_reset_completed", actor_user_id=user.id, target_type="user", target_id=str(user.id)
        )
        await self.db.commit()

    async def change_password(self, *, user: User, current_password: str, new_password: str) -> None:
        if not verify_password(current_password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
        user.password_hash = hash_password(new_password)
        await self.sessions.revoke_all_for_user(user.id)
        await self.db.commit()
