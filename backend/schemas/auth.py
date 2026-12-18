from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.core.security import validate_password_strength


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=200)
    nationality_code: str | None = Field(default=None, min_length=2, max_length=8)
    role: str | None = Field(default=None)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        validate_password_strength(v)
        return v

    @field_validator("role")
    @classmethod
    def reject_admin_self_assignment(cls, v: str | None) -> str | None:
        if v is not None and v.strip().lower() != "fan":
            raise ValueError("Public registration only permits the 'fan' role.")
        return v


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_minutes: int


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    is_active: bool
    created_at: datetime
    display_name: str | None = None
    nationality_code: str | None = None
    demo_data_notice: str = "Demo account on MIDAAN 2030 prototype platform."


class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    nationality_code: str | None = Field(default=None, min_length=2, max_length=8)
    role: str | None = Field(default=None)
    is_active: bool | None = Field(default=None)

    @field_validator("role", "is_active")
    @classmethod
    def forbid_privilege_change(cls, v):
        if v is not None:
            raise ValueError("Updating role or account activation status is not permitted here.")
        return v