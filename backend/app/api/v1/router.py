from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    agents,
    auth,
    billing,
    databases,
    github,
    monitoring,
    optimization,
    query_intelligence,
    slack,
    workspaces,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(workspaces.router)
api_router.include_router(databases.router)
api_router.include_router(query_intelligence.router)
api_router.include_router(optimization.router)
api_router.include_router(monitoring.alerts_router)
api_router.include_router(monitoring.connection_monitoring_router)
api_router.include_router(billing.router)
api_router.include_router(billing.webhook_router)
api_router.include_router(github.router)
api_router.include_router(github.callback_router)
api_router.include_router(slack.router)
api_router.include_router(slack.callback_router)
api_router.include_router(agents.router)
api_router.include_router(agents.agent_router)
