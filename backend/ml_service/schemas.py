from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FraudPredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tx_count_1h: int = Field(..., ge=0, le=10000)
    tx_count_24h: int = Field(..., ge=0, le=100000)
    failed_payments_24h: int = Field(..., ge=0, le=10000)
    avg_seconds_between_tx: float = Field(..., ge=0.0, le=10_000_000.0)
    account_age_days: int = Field(..., ge=0, le=50000)
    ticket_qty: int = Field(..., ge=1, le=500)
    shared_signal_accounts: int = Field(..., ge=1, le=100000)
    category_tier: Literal["Standard", "Premium", "VIP"]
    is_high_demand_match: int = Field(..., ge=0, le=1)

    @model_validator(mode="after")
    def validate_tx_windows(self) -> "FraudPredictRequest":
        if self.tx_count_24h < self.tx_count_1h:
            raise ValueError("tx_count_24h must be greater than or equal to tx_count_1h")
        return self


class RiskIndicator(BaseModel):
    feature: str
    transformed_value: float
    contribution: float
    direction: Literal["increases_risk", "decreases_risk"]


class FraudPredictResponse(BaseModel):
    predicted_class: int = Field(..., ge=0, le=1)
    suspicious_probability: float = Field(..., ge=0.0, le=1.0)
    risk_category: Literal["Low", "Medium", "High"]
    model_version: str
    data_origin: str
    human_review_recommendation: str
    risk_indicators: list[RiskIndicator] = Field(default_factory=list)


class DemandForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host_city: str = Field(..., min_length=1, max_length=120)
    reported_net_capacity: float = Field(..., ge=0.0, le=1_000_000.0)
    match_stage: str = Field(..., min_length=1, max_length=80)
    ticket_category: str = Field(..., min_length=1, max_length=80)
    price_usd_demo: float = Field(..., ge=0.0, le=1_000_000.0)
    days_before_match: int = Field(..., ge=0, le=3650)
    is_weekend: int = Field(..., ge=0, le=1)
    popularity_proxy: float = Field(..., ge=0.0, le=1.0)

    @field_validator("host_city", "match_stage", "ticket_category")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("String field must not be blank")
        return cleaned


class DemandForecastResponse(BaseModel):
    predicted_potential_demand: float = Field(..., ge=0.0)
    reported_stadium_capacity: float = Field(..., ge=0.0)
    capacity_pressure_ratio: float | None = Field(default=None, ge=0.0)
    estimated_unmet_demand: float | None = Field(default=None, ge=0.0)
    model_version: str
    data_origin: str
    synthetic_data_disclaimer: str
    demand_type_note: str
