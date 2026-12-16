from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import ConflictException, UnauthorizedException
from app.core.security import create_access_token, hash_password, verify_password
from app.models.customer import Customer
from app.schemas.auth import CustomerCreate, CustomerResponse


settings = get_settings()


async def register_customer(db: AsyncSession, customer_in: CustomerCreate) -> Customer:
    existing = await db.execute(
        select(Customer).where(Customer.email == customer_in.email)
    )
    if existing.scalar_one_or_none():
        raise ConflictException("Email already registered")

    customer = Customer(
        email=customer_in.email,
        hashed_password=hash_password(customer_in.password),
        full_name=customer_in.full_name,
    )
    db.add(customer)
    await db.commit()
    await db.refresh(customer)
    return customer


async def authenticate_customer(
    db: AsyncSession, email: str, password: str
) -> Customer:
    result = await db.execute(select(Customer).where(Customer.email == email))
    customer = result.scalar_one_or_none()
    if not customer or not verify_password(password, customer.hashed_password):
        raise UnauthorizedException("Incorrect email or password")
    if not customer.is_active:
        raise UnauthorizedException("Inactive customer")
    return customer


async def get_customer_by_id(db: AsyncSession, customer_id) -> Optional[Customer]:
    result = await db.execute(select(Customer).where(Customer.id == customer_id))
    return result.scalar_one_or_none()


def create_token_response(customer_id) -> TokenResponse:
    from app.schemas.auth import TokenResponse

    access_token = create_access_token(data={"sub": str(customer_id)})
    return TokenResponse(
        access_token=access_token,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )