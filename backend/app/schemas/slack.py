from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SlackAuthorizeUrlResponse(BaseModel):
    authorize_url: str


class SlackConnectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    team_name: str
    default_channel_id: str | None
    default_channel_name: str | None
    notify_regressions: bool
    notify_connection_failures: bool
    notify_payment_failed: bool
    created_at: datetime


class SlackChannelResponse(BaseModel):
    id: str
    name: str


class UpdateSlackPreferencesRequest(BaseModel):
    default_channel_id: str | None = None
    default_channel_name: str | None = None
    notify_regressions: bool | None = None
    notify_connection_failures: bool | None = None
    notify_payment_failed: bool | None = None
