import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CreateAgentConnectionRequest(BaseModel):
    name: str
    host: str
    port: int = 5432
    database_name: str
    username: str


class AgentEnrollmentResponse(BaseModel):
    connection_id: uuid.UUID
    enrollment_token: str


class EnrollRequest(BaseModel):
    enrollment_token: str


class EnrollResponse(BaseModel):
    agent_id: uuid.UUID
    api_key: str


class HeartbeatRequest(BaseModel):
    version: str
    postgres_version: str | None = None
    pg_stat_statements_available: bool = False


class QueryStatItem(BaseModel):
    query: str
    calls: int
    total_exec_time_ms: float
    mean_exec_time_ms: float
    min_exec_time_ms: float
    max_exec_time_ms: float
    rows: int
    shared_blks_hit: int = 0
    shared_blks_read: int = 0


class SubmitQueryStatsRequest(BaseModel):
    stats: list[QueryStatItem]


class SubmitQueryStatsResponse(BaseModel):
    ingested_count: int


class AgentCommandResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    command_type: str
    sql_text: str


class SubmitCommandResultRequest(BaseModel):
    succeeded: bool
    plan_json: dict | None = None
    planning_time_ms: float | None = None
    execution_time_ms: float | None = None
    error: str | None = None


class EnqueueExplainRequest(BaseModel):
    sql: str


class AgentCommandStatusResponse(BaseModel):
    id: uuid.UUID
    status: str
    error: str | None = None


class AgentConnectionSummary(BaseModel):
    id: str
    name: str


class AgentStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID
    status: str
    agent_version: str | None
    postgres_version: str | None
    pg_stat_statements_available: bool
    last_seen_at: datetime | None
