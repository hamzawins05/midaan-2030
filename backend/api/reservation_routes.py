from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import Match, Reservation, ReservationAttendee, TicketCategory, User
from backend.schemas.reservation import (
    ReservationAttendeeSummary,
    ReservationCreateRequest,
    ReservationListResponse,
    ReservationResponse,
)
from backend.services.reservation_service import (
    ReservationConflictError,
    ReservationForbiddenError,
    ReservationNotFoundError,
    ReservationValidationError,
    cancel_reservation,
    create_reservation,
)

router = APIRouter(tags=["Reservations & Inventory Holds"])


def _serialize_reservation(db: Session, reservation: Reservation) -> ReservationResponse:
    match = db.scalar(select(Match).where(Match.id == reservation.match_id))
    match_code = match.match_code if match is not None else f"MATCH-{reservation.match_id}"

    ra_rows = db.scalars(
        select(ReservationAttendee)
        .where(ReservationAttendee.reservation_id == reservation.id)
        .order_by(ReservationAttendee.id.asc())
    ).all()

    cat_ids = {r.category_id for r in ra_rows}
    categories = {
        c.id: c
        for c in (
            db.scalars(select(TicketCategory).where(TicketCategory.id.in_(cat_ids))).all()
            if cat_ids
            else []
        )
    }

    items = [
        ReservationAttendeeSummary(
            id=r.id,
            attendee_profile_id=r.attendee_profile_id,
            category_id=r.category_id,
            category_code=categories[r.category_id].code if r.category_id in categories else "UNKNOWN",
            unit_price_usd=r.unit_price_usd,
            status=r.status,
        )
        for r in ra_rows
    ]

    return ReservationResponse(
        id=reservation.id,
        purchaser_user_id=reservation.purchaser_user_id,
        match_id=reservation.match_id,
        match_code=match_code,
        status=reservation.status,
        total_amount_usd=reservation.total_amount_usd,
        expires_at=reservation.expires_at,
        cancelled_at=reservation.cancelled_at if hasattr(reservation, "cancelled_at") else None,
        created_at=reservation.created_at,
        items=items,
    )


def _map_reservation_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ReservationNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ReservationForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ReservationValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, ReservationConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Reservation error.")


@router.post("/api/v1/reservations", response_model=ReservationResponse, status_code=status.HTTP_201_CREATED)
def create_reservation_endpoint(
    payload: ReservationCreateRequest,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReservationResponse:
    effective_key = idempotency_header or payload.idempotency_key
    try:
        reservation = create_reservation(
            db,
            current_user=current_user,
            match_id=payload.match_id,
            items=payload.items,
            idempotency_key=effective_key,
        )
    except Exception as exc:
        raise _map_reservation_error(exc) from exc
    return _serialize_reservation(db, reservation)


@router.get("/api/v1/reservations", response_model=ReservationListResponse)
def list_reservations_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReservationListResponse:
    stmt = select(Reservation)
    if current_user.role != "admin":
        stmt = stmt.where(Reservation.purchaser_user_id == current_user.id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Reservation.id.desc()).limit(limit).offset(offset)).all()
    return ReservationListResponse(
        items=[_serialize_reservation(db, r) for r in rows],
        total=int(total),
    )


@router.get("/api/v1/reservations/{reservation_id}", response_model=ReservationResponse)
def get_reservation_endpoint(
    reservation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReservationResponse:
    reservation = db.scalar(select(Reservation).where(Reservation.id == reservation_id))
    if reservation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reservation not found.")
    if current_user.role != "admin" and reservation.purchaser_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to view this reservation.",
        )
    return _serialize_reservation(db, reservation)


@router.post("/api/v1/reservations/{reservation_id}/cancel", response_model=ReservationResponse)
def cancel_reservation_endpoint(
    reservation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReservationResponse:
    try:
        reservation = cancel_reservation(
            db,
            reservation_id=reservation_id,
            current_user=current_user,
        )
    except Exception as exc:
        raise _map_reservation_error(exc) from exc
    return _serialize_reservation(db, reservation)