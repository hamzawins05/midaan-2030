from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel, ConfigDict


class TeamSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    data_origin: str


class StadiumSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    city: str
    reported_net_capacity: int
    data_origin: str
    is_demo_data: bool = True
    capacity_disclaimer: str = "Illustrative demo capacity; not an official FIFA 2030 operational figure."


class StadiumListResponse(BaseModel):
    items: list[StadiumSummary]
    total: int
    limit: int
    offset: int
    is_demo_data: bool = True


class MatchSummary(BaseModel):
    id: int
    match_code: str
    stage: str
    kickoff_at: datetime
    is_high_demand_demo: bool
    data_origin: str
    is_demo_data: bool = True
    demo_notice: str = "Illustrative demo fixture for MIDAAN 2030 prototype; not an official 2030 fixture."
    stadium: StadiumSummary
    home_team: TeamSummary
    away_team: TeamSummary


class MatchListResponse(BaseModel):
    items: list[MatchSummary]
    total: int
    limit: int
    offset: int
    is_demo_data: bool = True


class CategoryInventoryItem(BaseModel):
    category_id: int
    category_code: str
    demo_price_usd: Decimal
    currency: str = "USD"
    available_count: int
    total_allocatable: int
    data_origin: str


class MatchInventoryResponse(BaseModel):
    match_id: int
    match_code: str
    data_origin: str
    is_demo_data: bool = True
    categories: list[CategoryInventoryItem]
    data_distinction_note: str = (
        "Shows illustrative demo category inventory only. "
        "Potential demand is modeled separately by the demand ML service; confirmed ticket sales are not yet active."
    )