from typing import Any
from uuid import UUID

from pydantic import BaseModel


class N8nCallbackRequest(BaseModel):
    analysis_id: UUID
    customer_id: UUID
    status: str
    report: dict[str, Any] | None = None
    error_message: str | None = None
    n8n_execution_id: str | None = None


class N8nCallbackResponse(BaseModel):
    status: str
    message: str