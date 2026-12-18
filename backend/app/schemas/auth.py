import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models import UserRole


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ActivateAccountRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=10, max_length=128)


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    school_id: uuid.UUID
    email: EmailStr
    role: UserRole
    full_name: str
    is_active: bool

    model_config = {"from_attributes": True}


class AuthStatusResponse(BaseModel):
    user: UserProfileResponse
    csrf_token: str


class MessageResponse(BaseModel):
    message: str


class AccessLogItem(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    request_id: str
    outcome: str
    created_at: datetime

    model_config = {"from_attributes": True}
