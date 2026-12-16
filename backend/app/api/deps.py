from collections.abc import AsyncGenerator
from uuid import UUID

from app.core.config import get_settings
from app.core.database import get_db as get_db_session
from app.core.exceptions import UnauthorizedException
from app.core.security import decode_access_token
from app.models.customer import Customer
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

settings = get_settings()
security = HTTPBearer(auto_error=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with get_db_session() as session:
        yield session


async def get_current_customer_id(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    if not credentials:
        raise UnauthorizedException("Missing authorization header")
    try:
        payload = decode_access_token(credentials.credentials)
        customer_id: str = payload.get("sub")
        if not customer_id:
            raise UnauthorizedException("Invalid token payload")
        return customer_id
    except jwt.ExpiredSignatureError:
        raise UnauthorizedException("Token has expired")
    except jwt.JWTError:
        raise UnauthorizedException("Invalid token")


async def get_current_customer(
    customer_id: str = Depends(get_current_customer_id),
    db: AsyncSession = Depends(get_db),
) -> Customer:
    result = await db.execute(select(Customer).where(Customer.id == UUID(customer_id)))
    customer = result.scalar_one_or_none()
    if not customer:
        raise UnauthorizedException("Customer not found")
    return customer