from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import User
from backend.schemas.ticket import TicketItemResponse, TicketListResponse
from backend.services.ticket_service import (
    TicketForbiddenError,
    TicketNotFoundError,
    build_qr_svg,
    get_authorized_ticket,
    list_accessible_tickets,
    serialize_ticket,
)

router = APIRouter(tags=["Digital Tickets"])


@router.get("/api/v1/tickets", response_model=TicketListResponse)
def list_tickets_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketListResponse:
    tickets = list_accessible_tickets(db, user=current_user)
    items = [TicketItemResponse(**serialize_ticket(db, t)) for t in tickets]
    return TicketListResponse(items=items, total=len(items))


@router.get("/api/v1/tickets/{ticket_id}", response_model=TicketItemResponse)
def get_ticket_endpoint(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketItemResponse:
    try:
        ticket = get_authorized_ticket(db, user=current_user, ticket_id=ticket_id)
    except TicketNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TicketForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return TicketItemResponse(**serialize_ticket(db, ticket))


@router.get("/api/v1/tickets/{ticket_id}/qr")
def get_ticket_qr_endpoint(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    try:
        ticket = get_authorized_ticket(db, user=current_user, ticket_id=ticket_id)
    except TicketNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TicketForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    svg_payload = build_qr_svg(f"{ticket.ticket_code}:{ticket.status}")
    return Response(content=svg_payload, media_type="image/svg+xml")