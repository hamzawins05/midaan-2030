from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class AttendeeCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=200)
    nationality_code: str = Field(..., min_length=2, max_length=8)
    identity_document_ref: str = Field(..., min_length=4, max_length=128)
    document_type: str = Field(default="PASSPORT", min_length=2, max_length=32)
    identity_hmac_hash: str | None = Field(default=None)

    @field_validator("identity_hmac_hash")
    @classmethod
    def forbid_client_hash(cls, v: str | None) -> str | None:
        if v is not None:
            raise ValueError("Clients cannot supply identity hashes directly.")
        return v


class AttendeeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    nationality_code: str | None = Field(default=None, min_length=2, max_length=8)
    verification_status: str | None = Field(default=None)
    identity_hmac_hash: str | None = Field(default=None)

    @field_validator("verification_status", "identity_hmac_hash")
    @classmethod
    def forbid_restricted_fields(cls, v):
        if v is not None:
            raise ValueError("Updating verification status or identity fingerprint directly is forbidden.")
        return v


class SimulatedVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simulated_outcome: Literal["pending", "verified", "rejected", "expired"] = "verified"
    expires_in_minutes: int | None = Field(default=1440, ge=1, le=43200)


class AttendeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id: int
    owner_user_id: int | None
    full_name: str
    nationality_code: str
    verification_status: str
    verified_at: datetime | None = None
    verification_expires_at: datetime | None = None
    verification_provider_mode: str = "simulated_prototype"
    created_at: datetime
    privacy_notice: str = (
        "Raw identity documents are never stored and identity fingerprints are never exposed."
    )


class AttendeeListResponse(BaseModel):
    items: list[AttendeeResponse]
    total: int