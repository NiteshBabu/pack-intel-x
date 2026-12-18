from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ConnectResponse(BaseModel):
    authorization_url: str
    state: str


class StatusResponse(BaseModel):
    connected: bool
    email: str | None = None


class IntegrationResponse(BaseModel):
    id: UUID
    customer_id: UUID
    email: str
    connected_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DisconnectResponse(BaseModel):
    message: str