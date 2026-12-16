from uuid import UUID

from app.core.config import get_settings
from app.core.exceptions import ForbiddenException, NotFoundException
from app.models.analysis import Analysis
from app.models.email_delivery import EmailDelivery
from app.schemas.analysis import (
    AnalysisCreate,
    AnalysisListResponse,
    AnalysisResponse,
    AnalysisSendRequest,
    AnalysisUpdate,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

settings = get_settings()


async def create_analysis(
    db: AsyncSession, customer_id: UUID, analysis_in: AnalysisCreate
) -> Analysis:
    analysis = Analysis(
        customer_id=customer_id,
        company_name=analysis_in.company_name,
        company_website=analysis_in.company_website,
        company_description=analysis_in.company_description,
        competitors=[c.model_dump() for c in analysis_in.competitors],
        priorities=analysis_in.priorities,
        recipient_email=str(analysis_in.recipient_email)
        if analysis_in.recipient_email
        else None,
        status="queued",
    )
    db.add(analysis)
    await db.commit()
    await db.refresh(analysis)
    return analysis


async def get_analysis_by_id(
    db: AsyncSession, analysis_id: UUID, customer_id: UUID
) -> Analysis:
    result = await db.execute(
        select(Analysis).where(
            Analysis.id == analysis_id, Analysis.customer_id == customer_id
        )
    )
    analysis = result.scalar_one_or_none()
    if not analysis:
        raise NotFoundException("Analysis not found")
    return analysis


async def list_analyses(
    db: AsyncSession, customer_id: UUID, page: int = 1, size: int = 20
) -> AnalysisListResponse:
    offset = (page - 1) * size
    result = await db.execute(
        select(Analysis)
        .where(Analysis.customer_id == customer_id)
        .order_by(Analysis.created_at.desc())
        .offset(offset)
        .limit(size)
    )
    items = result.scalars().all()

    count_result = await db.execute(
        select(Analysis).where(Analysis.customer_id == customer_id)
    )
    total = len(count_result.scalars().all())

    return AnalysisListResponse(
        items=[AnalysisResponse.model_validate(item) for item in items],
        total=total,
        page=page,
        size=size,
    )


async def update_analysis(
    db: AsyncSession, analysis_id: UUID, customer_id: UUID, update_in: AnalysisUpdate
) -> Analysis:
    analysis = await get_analysis_by_id(db, analysis_id, customer_id)

    update_data = update_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(analysis, field, value)

    await db.commit()
    await db.refresh(analysis)
    return analysis


async def create_email_delivery(
    db: AsyncSession, customer_id: UUID, analysis_id: UUID, recipient_email: str
) -> EmailDelivery:
    delivery = EmailDelivery(
        customer_id=customer_id,
        analysis_id=analysis_id,
        recipient_email=recipient_email,
        status="pending",
    )
    db.add(delivery)
    await db.commit()
    await db.refresh(delivery)
    return delivery


async def update_email_delivery_status(
    db: AsyncSession,
    delivery_id: UUID,
    status: str,
    error_message: str | None = None,
) -> EmailDelivery:
    result = await db.execute(
        select(EmailDelivery).where(EmailDelivery.id == delivery_id)
    )
    delivery = result.scalar_one_or_none()
    if not delivery:
        raise NotFoundException("Email delivery not found")

    delivery.status = status
    if error_message:
        delivery.error_message = error_message
    if status == "sent":
        from datetime import datetime, timezone
        delivery.sent_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(delivery)
    return delivery