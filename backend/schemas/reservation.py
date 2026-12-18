from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReservationAttendeeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attendee_profile_id: int = Field(..., gt=0)
    category_id: int = Field(..., gt=0)


class ReservationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: int = Field(..., gt=0)
    items: list[ReservationAttendeeInput] = Field(..., min_length=1, max_length=8)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)
    total_amount_usd: Decimal | None = Field(default=None)

    @field_validator("total_amount_usd")
    @classmethod
    def reject_client_total(cls, v: Decimal | None) -> Decimal | None:
        if v is not None:
            raise ValueError("Client-supplied reservation totals are not accepted.")
        return v

    @field_validator("items")
    @classmethod
    def require_distinct_attendees(cls, items: list[ReservationAttendeeInput]) -> list[ReservationAttendeeInput]:
        seen: set[int] = set()
        for item in items:
            if item.attendee_profile_id in seen:
                raise ValueError("Each ticket position in a reservation must use a distinct attendee profile.")
            seen.add(item.attendee_profile_id)
        return items


class ReservationAttendeeSummary(BaseModel):
    id: int
    attendee_profile_id: int
    category_id: int
    category_code: str
    unit_price_usd: Decimal
    status: str


class ReservationResponse(BaseModel):
    id: int
    purchaser_user_id: int
    match_id: int
    match_code: str
    status: str
    currency: str = "USD"
    total_amount_usd: Decimal
    expires_at: datetime
    cancelled_at: datetime | None = None
    created_at: datetime
    items: list[ReservationAttendeeSummary]
    demo_notice: str = (
        "Prototype reservation hold only; payment processing and ticket issuance are not implemented in Milestone D."
    )


class ReservationListResponse(BaseModel):
    items: list[ReservationResponse]
    total: int