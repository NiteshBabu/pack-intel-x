import secrets
from datetime import datetime, timedelta, timezone

from app.api.deps import get_current_customer_id, get_db
from app.core.config import get_settings
from app.core.exceptions import NotFoundException, UnauthorizedException
from app.models.customer import Customer
from app.schemas.integration import ConnectResponse, StatusResponse
from app.services.encryption_service import encrypt_token
from app.services.google_oauth_service import (
    exchange_code_for_tokens,
    get_authorization_url,
    get_user_info,
)
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

settings = get_settings()

router = APIRouter(prefix="/google", tags=["integrations"])


@router.get("/connect", response_model=ConnectResponse)
async def google_connect(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> ConnectResponse:
    from uuid import UUID as UUIDType

    customer_uuid = UUIDType(customer_id)
    state = f"{customer_uuid}:{secrets.token_urlsafe(32)}"
    authorization_url = get_authorization_url(state)
    return ConnectResponse(authorization_url=authorization_url, state=state)


@router.get("/callback")
async def google_callback(
    code: str = Query(...),
    state: str = Query(...),
    db=Depends(get_db),
) -> RedirectResponse:
    from uuid import UUID as UUIDType

    # Parse state to get customer_id
    try:
        customer_id_str = state.split(":")[0]
        customer_uuid = UUIDType(customer_id_str)
    except (ValueError, IndexError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid state parameter"
        )

    # Exchange code for tokens
    token_response = await exchange_code_for_tokens(code)

    # Get user info
    access_token = token_response.get("access_token")
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No access token received"
        )

    user_info = await get_user_info(access_token)
    email = user_info.get("email")

    # Store/update connected email account
    from app.models.connected_email import ConnectedEmailAccount

    result = await db.execute(
        select(ConnectedEmailAccount).where(
            ConnectedEmailAccount.customer_id == customer_uuid
        )
    )
    existing = result.scalar_one_or_none()

    encrypted = encrypt_token(access_token)
    refresh_encrypted = None
    if token_response.get("refresh_token"):
        refresh_encrypted = encrypt_token(token_response["refresh_token"])

    expires_in = token_response.get("expires_in", 3600)
    token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

    if existing:
        existing.email = email
        existing.access_token_encrypted = encrypted
        existing.refresh_token_encrypted = refresh_encrypted
        existing.token_expires_at = token_expires_at
        await db.commit()
    else:
        account = ConnectedEmailAccount(
            customer_id=customer_uuid,
            email=email,
            access_token_encrypted=encrypted,
            refresh_token_encrypted=refresh_encrypted,
            token_expires_at=token_expires_at,
        )
        db.add(account)
        await db.commit()

    # Redirect to frontend
    frontend_url = settings.FRONTEND_URL
    return RedirectResponse(url=f"{frontend_url}/integrations/google/success")


@router.get("/status", response_model=StatusResponse)
async def google_status(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> StatusResponse:
    import uuid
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


@router.delete("/disconnect")
async def google_disconnect(
    customer_id: str = Depends(get_current_customer_id),
    db=Depends(get_db),
) -> dict:
    import uuid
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

    return {"message": "Disconnected successfully"}