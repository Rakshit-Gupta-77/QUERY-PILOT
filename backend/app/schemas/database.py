import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConnectionTestStatus, SSLMode


class CreateDatabaseConnectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = Field(min_length=1, max_length=255)
    username: str = Field(min_length=1, max_length=255)
    password: str
    ssl_mode: SSLMode = SSLMode.PREFER


class DatabaseConnectionResponse(BaseModel):
    """Never includes the password or its ciphertext — see section 14 of the spec."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    host: str
    port: int
    database_name: str
    username: str
    ssl_mode: SSLMode
    last_tested_at: datetime | None
    last_test_status: ConnectionTestStatus
    last_test_error: str | None
    postgres_version: str | None
    pg_stat_statements_available: bool
    last_discovered_at: datetime | None
    table_count: int = 0
    connection_mode: str = "DIRECT"


class TestConnectionResponse(BaseModel):
    success: bool
    postgres_version: str | None = None
    pg_stat_statements_available: bool = False
    error: str | None = None


class DiscoveredColumnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    column_name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool
    ordinal_position: int


class DiscoveredIndexResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    index_name: str
    index_definition: str
    is_unique: bool
    is_primary: bool


class DiscoveredForeignKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    column_name: str
    references_schema: str
    references_table: str
    references_column: str


class DiscoveredTableResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    schema_name: str
    table_name: str
    approximate_row_count: int | None
    columns: list[DiscoveredColumnResponse]
    indexes: list[DiscoveredIndexResponse]
    foreign_keys: list[DiscoveredForeignKeyResponse]


class DiscoveryResultResponse(BaseModel):
    table_count: int
    discovered_at: datetime
