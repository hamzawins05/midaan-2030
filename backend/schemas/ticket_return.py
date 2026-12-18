from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator


class TicketReturnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=512)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    refund_amount_usd: Decimal | None = Field(default=None)
    original_amount_usd: Decimal | None = Field(default=None)

    @field_validator("refund_amount_usd", "original_amount_usd")
    @classmethod
    def forbid_client_amounts(cls, v: Decimal | None) -> Decimal | None:
        if v is not None:
            raise ValueError("Client-supplied ticket or refund amounts are not accepted.")
        return v


class TicketReturnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=False)

    id: int
    ticket_id: int
    ticket_code: str
    ticket_status: str
    qr_active: bool
    reservation_id: int
    reservation_status: str
    payment_id: int
    payment_status: str
    policy_code: str
    original_amount_usd: Decimal | None = None
    refund_amount_usd: Decimal
    currency: str
    simulation_mode: str = "simulated_only"
    is_simulated_refund: bool = True
    refund_status: str
    reason: str | None = None
    created_at: datetime
    processed_at: datetime | None = None


class TicketReturnListResponse(BaseModel):
    items: list[TicketReturnResponse]
    total: int