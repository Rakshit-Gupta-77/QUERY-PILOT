import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import TokenType, decode_token
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.repositories.user_repository import UserRepository
from app.repositories.workspace_repository import WorkspaceRepository

bearer_scheme = HTTPBearer(auto_error=False)

_ROLE_RANK = {
    WorkspaceRole.VIEWER: 0,
    WorkspaceRole.DEVELOPER: 1,
    WorkspaceRole.ADMIN: 2,
    WorkspaceRole.OWNER: 3,
}


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = decode_token(credentials.credentials, TokenType.ACCESS)
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")

    user = await UserRepository(db).get_by_id(uuid.UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return user


async def get_workspace_membership(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMember:
    """Server-side authorization: never trust a workspace_id supplied by the client
    without verifying the current user actually belongs to it."""
    membership = await WorkspaceRepository(db).get_membership(workspace_id=workspace_id, user_id=user.id)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return membership


def require_role(minimum_role: WorkspaceRole):
    async def dependency(membership: WorkspaceMember = Depends(get_workspace_membership)) -> WorkspaceMember:
        if _ROLE_RANK[membership.role] < _ROLE_RANK[minimum_role]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions for this action")
        return membership

    return dependency


async def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    """Gates the admin dashboard — a completely separate authorization axis
    from workspace RBAC (require_role above). A workspace OWNER has no more
    access here than any other user; only User.is_superadmin does. There is
    no API path that sets this flag — see app/scripts/promote_admin.py."""
    if not user.is_superadmin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user
