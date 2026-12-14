"""Request and response schemas for authentication and account endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    # Optional for API clients (a free one is generated); the registration page asks for one.
    username: str | None = Field(default=None, max_length=40)
    ui_language: Literal["en", "ka"] = "en"
    accept_terms: bool = False


class UsernameAvailabilityResponse(BaseModel):
    username: str
    available: bool
    reason: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=128)


class MessageResponse(BaseModel):
    message: str


class AdminBanRequest(BaseModel):
    # 1, 7 or 30 days; null bans the account permanently.
    days: Literal[1, 7, 30] | None = None


class UserResponse(BaseModel):
    id: UUID
    email: str
    display_name: str
    username: str | None = None
    has_password: bool = True
    google_linked: bool = False
    avatar_url: str | None = None
    role: str
    ui_language: str
    email_verified_at: datetime | None
    is_active: bool = True
    banned_until: datetime | None = None
    last_login_at: datetime | None = None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class RegisterResponse(BaseModel):
    user: UserResponse
    message: str


class SessionResponse(BaseModel):
    user: UserResponse


class ChangePasswordRequest(BaseModel):
    # Empty for accounts created with Google that have no password yet.
    current_password: str = Field(default="", max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class UpdateProfileRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    ui_language: Literal["en", "ka"] | None = None


class DeleteAccountRequest(BaseModel):
    password: str = Field(default="", max_length=128)


class AdminUserListResponse(BaseModel):
    items: list[UserResponse]
    total: int
    limit: int
    offset: int


class AdminSetActiveRequest(BaseModel):
    is_active: bool


class AdminSetRoleRequest(BaseModel):
    role: Literal["user", "admin"]


class AdminUsageResponse(BaseModel):
    users_total: int
    users_active: int
    users_verified: int
    users_admin: int


class GoogleConfigResponse(BaseModel):
    enabled: bool


class GooglePendingResponse(BaseModel):
    email: str
    display_name: str
    suggested_username: str


class GoogleCompleteRequest(BaseModel):
    username: str = Field(max_length=40)
    accept_terms: bool = False
    ui_language: Literal["en", "ka"] = "en"


class GoogleCompleteResponse(BaseModel):
    user: UserResponse
    next: str
