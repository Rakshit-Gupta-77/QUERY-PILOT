from datetime import datetime

from pydantic import BaseModel, ConfigDict


class InstallUrlResponse(BaseModel):
    install_url: str


class GitHubConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    installation_id: int
    account_login: str
    account_type: str
    created_at: datetime


class RepositoryResponse(BaseModel):
    id: int
    full_name: str
    private: bool
    default_branch: str


class ReviewRepositoryRequest(BaseModel):
    owner: str
    repo: str
    ref: str | None = None


class StaticFindingResponse(BaseModel):
    statement_index: int
    safety_class: str
    select_star: bool
    snippet: str


class FileReviewResponse(BaseModel):
    path: str
    findings: list[StaticFindingResponse]
    ai_summary: str | None
    ai_suggestions: list[str]
