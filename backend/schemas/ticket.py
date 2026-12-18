from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel


class TicketItemResponse(BaseModel):
    id: int
    ticket_code: str
    reservation_id: int
    reservation_attendee_id: int
    match_id: int
    match_code: str
    stadium_name: str | None = None
    stadium_city: str | None = None
    category_id: int
    category_code: str
    attendee_display_name: str
    status: str
    qr_active: bool
    qr_reference: str
    qr_image_endpoint: str
    is_demo_data: bool = True
    issued_at: datetime


class TicketListResponse(BaseModel):
    items: list[TicketItemResponse]
    total: int