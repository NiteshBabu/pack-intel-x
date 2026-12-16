from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr


class CustomerBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None


class CustomerCreate(CustomerBase):
    password: str


class CustomerResponse(CustomerBase):
    id: UUID
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class RegisterRequest(CustomerCreate):
    pass


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int