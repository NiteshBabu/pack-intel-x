from app.api.deps import get_current_customer_id, get_db
from app.core.exceptions import NotFoundException
from app.models.customer import Customer
from app.schemas.auth import (
    CustomerResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services.auth_service import (
    authenticate_customer,
    create_token_response,
    get_customer_by_id,
    register_customer,
)
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
async def register(
    customer_in: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> Customer:
    return await register_customer(db, customer_in)


@router.post("/login", response_model=TokenResponse)
async def login(
    credentials: LoginRequest,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    customer = await authenticate_customer(db, credentials.email, credentials.password)
    return create_token_response(customer.id)


@router.get("/me", response_model=CustomerResponse)
async def get_me(
    customer_id: str = Depends(get_current_customer_id),
    db: AsyncSession = Depends(get_db),
) -> Customer:
    from uuid import UUID

    customer = await get_customer_by_id(db, UUID(customer_id))
    if not customer:
        raise NotFoundException("Customer not found")
    return customer