import hashlib
import hmac
import json
from typing import Any

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.models.customer import Customer
from app.schemas.analysis import AnalysisUpdate
from app.schemas.webhook import N8nCallbackRequest, N8nCallbackResponse
from app.services.analysis_service import update_analysis
from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import select

settings = get_settings()

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def verify_hmac_signature(
    payload: bytes, signature: str, secret: str
) -> bool:
    expected = hmac.new(
        secret.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(f"sha256={expected}", signature)


@router.post("/n8n/callback", response_model=N8nCallbackResponse)
async def n8n_callback(
    request: Request,
    x_n8n_signature: str = Header(None, alias="X-N8N-Signature"),
    db=Depends(get_db),
) -> Any:
    body = await request.body()

    if not x_n8n_signature:
        raise UnauthorizedException("Missing signature header")

    if not verify_hmac_signature(body, x_n8n_signature, settings.N8N_CALLBACK_SECRET):
        raise UnauthorizedException("Invalid signature")

    try:
        payload = json.loads(body)
        callback_request = N8nCallbackRequest(**payload)
    except (json.JSONDecodeError, ValueError):
        raise UnauthorizedException("Invalid payload")

    analysis_id = callback_request.analysis_id
    customer_id = callback_request.customer_id

    from app.models.analysis import Analysis

    result = await db.execute(
        select(Analysis).where(
            Analysis.id == analysis_id, Analysis.customer_id == customer_id
        )
    )
    analysis = result.scalar_one_or_none()
    if not analysis:
        raise NotFoundException("Analysis not found")

    update_in = AnalysisUpdate(
        status=callback_request.status,
        report=callback_request.report,
        error_message=callback_request.error_message,
        n8n_execution_id=callback_request.n8n_execution_id,
    )

    await update_analysis(db, analysis_id, customer_id, update_in)

    return N8nCallbackResponse(
        status="ok",
        message=f"Analysis {analysis_id} updated to {callback_request.status}",
    )