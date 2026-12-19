from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AnalysisStatusEnum(str):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class CompetitorBase(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    website: str | None = None


class AnalysisCreate(BaseModel):
    company_name: str
    company_website: str | None = None
    company_description: str | None = None
    competitors: list[CompetitorBase] = Field(default_factory=list)
    priorities: list[str] = Field(default_factory=list)
    recipient_email: EmailStr | None = None


class AnalysisResponse(BaseModel):
    id: UUID
    customer_id: UUID
    company_name: str
    company_website: str | None
    company_description: str | None
    competitors: list[dict] | None
    priorities: list[str] | None
    recipient_email: str | None
    status: str
    n8n_execution_id: str | None
    report: dict | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AnalysisListResponse(BaseModel):
    items: list[AnalysisResponse]
    total: int
    page: int
    size: int


class AnalysisUpdate(BaseModel):
    status: str | None = None
    report: dict | None = None
    error_message: str | None = None
    n8n_execution_id: str | None = None


class AnalysisSendRequest(BaseModel):
    recipient_email: EmailStr