import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.models.analysis import Analysis
from app.models.customer import Customer
from app.services.email_service import send_analysis_email

settings = get_settings()
logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal", tags=["internal"])


async def verify_internal_key(
    x_internal_api_key: str = Header(None, alias="X-Internal-API-Key"),
) -> None:
    if x_internal_api_key != settings.INTERNAL_API_KEY:
        raise UnauthorizedException("Invalid internal API key")


@router.post("/email/send")
async def internal_email_send(
    request_body: dict,
    x_internal_api_key: str = Header(None, alias="X-Internal-API-Key"),
    db=Depends(get_db),
) -> Any:
    await verify_internal_key(x_internal_api_key)

    analysis_id = request_body.get("analysis_id")
    customer_id = request_body.get("customer_id")
    recipient_email = request_body.get("recipient_email")

    if not all([analysis_id, customer_id, recipient_email]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required fields",
        )

    result = await db.execute(
        select(Analysis).where(
            Analysis.id == UUID(analysis_id),
            Analysis.customer_id == UUID(customer_id),
        )
    )
    analysis = result.scalar_one_or_none()
    if not analysis:
        raise NotFoundException("Analysis not found")

    result = await db.execute(
        select(Customer).where(Customer.id == UUID(customer_id))
    )
    customer = result.scalar_one_or_none()
    if not customer:
        raise NotFoundException("Customer not found")

    try:
        result = await send_analysis_email(
            db=db,
            analysis=analysis,
            customer=customer,
            recipient_email=recipient_email,
        )
        return {"status": "sent", "analysis_id": str(analysis_id), "detail": result}
    except Exception as exc:
        logger.exception(
            "Failed to send analysis email for analysis %s "
            "(customer %s, recipient %s)",
            analysis_id,
            customer_id,
            recipient_email,
        )
        return {"status": "failed", "error": str(exc)}