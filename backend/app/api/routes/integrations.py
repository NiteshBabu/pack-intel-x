from app.api.deps import get_current_customer_id, get_db
from app.core.config import get_settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.integrations.google.oauth import router as google_oauth_router
from app.models.customer import Customer
from app.schemas.integration import (
    ConnectResponse,
    DisconnectResponse,
    IntegrationResponse,
    StatusResponse,
)
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select

settings = get_settings()

router = APIRouter(prefix="/integrations", tags=["integrations"])

router.include_router(google_oauth_router)


@router.get("/status", response_model=StatusResponse)
async def integration_status(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> StatusResponse:
    from uuid import UUID as UUIDType

    customer_uuid = UUIDType(customer_id)
    result = await db.execute(
        select(Customer).where(Customer.id == customer_uuid)
    )
    customer = result.scalar_one_or_none()
    if not customer:
        raise NotFoundException("Customer not found")

    from app.models.connected_email import ConnectedEmailAccount

    result = await db.execute(
        select(ConnectedEmailAccount).where(
            ConnectedEmailAccount.customer_id == customer_uuid
        )
    )
    account = result.scalar_one_or_none()

    if not account:
        return StatusResponse(connected=False, email=None)

    return StatusResponse(connected=True, email=account.email)


@router.delete("/disconnect", response_model=DisconnectResponse)
async def integration_disconnect(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> DisconnectResponse:
    from uuid import UUID as UUIDType

    customer_uuid = UUIDType(customer_id)
    result = await db.execute(
        select(Customer).where(Customer.id == customer_uuid)
    )
    customer = result.scalar_one_or_none()
    if not customer:
        raise NotFoundException("Customer not found")

    from app.models.connected_email import ConnectedEmailAccount

    result = await db.execute(
        select(ConnectedEmailAccount).where(
            ConnectedEmailAccount.customer_id == customer_uuid
        )
    )
    account = result.scalar_one_or_none()
    if not account:
        raise NotFoundException("No connected email account")

    await db.delete(account)
    await db.commit()

    return DisconnectResponse(message="Disconnected successfully")