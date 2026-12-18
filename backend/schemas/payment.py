from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PaymentSimulateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reservation_id: int = Field(gt=0)
    simulated_outcome: Literal["succeeded", "failed"] = "succeeded"
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class PaymentResponse(BaseModel):
    id: int
    reservation_id: int
    reservation_status: str
    idempotency_key: str
    simulation_mode: str = "simulated_only"
    simulated_outcome: str
    amount_usd: Decimal
    status: str
    created_at: datetime