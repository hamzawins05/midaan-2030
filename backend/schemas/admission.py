from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


AdmissionOutcome = Literal[
    "admitted",
    "already_used",
    "invalid_credential",
    "ticket_inactive",
    "wrong_match",
]


class AdmissionValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qr_credential: str = Field(min_length=8, max_length=256)
    match_id: int = Field(gt=0)
    gate_code: str = Field(min_length=1, max_length=64, default="GATE-DEMO-01")


class AdmissionValidateResponse(BaseModel):
    outcome: AdmissionOutcome
    admitted: bool
    match_id: int
    gate_code: str
    ticket_code: str | None = None
    ticket_status: str | None = None
    simulation_mode: str = "demo_academic"
    validated_at: datetime