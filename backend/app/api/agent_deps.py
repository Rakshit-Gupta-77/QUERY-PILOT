from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.agent import Agent
from app.services.agent_service import AgentService

agent_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(agent_bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """Authenticates a private agent's own outbound calls — a completely
    separate credential space from user JWTs (see app.api.deps), verified
    the same way a password is (Argon2id) rather than trusted from a client-
    supplied agent id."""
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return await AgentService(db).authenticate(api_key=credentials.credentials)
