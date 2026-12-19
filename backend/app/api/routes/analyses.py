import logging
from typing import Any
from uuid import UUID

from app.api.deps import get_current_customer_id, get_db
from app.core.config import get_settings
from app.core.exceptions import NotFoundException
from app.models.customer import Customer
from app.schemas.analysis import (
    AnalysisCreate,
    AnalysisListResponse,
    AnalysisResponse,
    AnalysisSendRequest,
)
from app.services.analysis_service import (
    create_analysis,
    create_email_delivery,
    get_analysis_by_id,
    list_analyses,
    update_analysis,
)
from app.services.n8n_service import build_n8n_payload, trigger_analysis_webhook
from fastapi import APIRouter, Depends, status

settings = get_settings()
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analyses", tags=["analyses"])


@router.post(
    "",
    response_model=AnalysisResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_analysis_endpoint(
    analysis_in: AnalysisCreate,
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> Any:
    analysis = await create_analysis(
        db, UUID(customer_id), analysis_in
    )

    payload = build_n8n_payload(
        analysis_id=str(analysis.id),
        customer_id=str(analysis.customer_id),
        company={
            "name": analysis.company_name,
            "website": analysis.company_website or "",
            "description": analysis.company_description or "",
        },
        competitors=analysis.competitors or [],
        priorities=analysis.priorities or [],
        recipient_email=analysis.recipient_email or "",
    )

    try:
        await trigger_analysis_webhook(payload)
    except Exception as exc:
        logger.exception(
            "Failed to trigger n8n webhook for analysis %s "
            "(company=%s, customer=%s); analysis remains queued",
            analysis.id,
            analysis.company_name,
            analysis.customer_id,
        )

    return analysis


@router.get("", response_model=AnalysisListResponse)
async def list_analyses_endpoint(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
    page: int = 1,
    size: int = 20,
) -> Any:
    return await list_analyses(db, UUID(customer_id), page=page, size=size)


@router.get("/{analysis_id}", response_model=AnalysisResponse)
async def get_analysis_endpoint(
    analysis_id: str,
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> Any:
    return await get_analysis_by_id(db, UUID(analysis_id), UUID(customer_id))


@router.post("/{analysis_id}/send")
async def send_analysis_endpoint(
    analysis_id: str,
    send_request: AnalysisSendRequest,
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> Any:
    analysis = await get_analysis_by_id(
        db, UUID(analysis_id), UUID(customer_id)
    )

    delivery = await create_email_delivery(
        db, UUID(customer_id), UUID(analysis_id), send_request.recipient_email
    )

    return {
        "delivery_id": str(delivery.id),
        "status": delivery.status,
        "recipient_email": delivery.recipient_email,
    }