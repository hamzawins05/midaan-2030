from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import Payment, Reservation, User
from backend.schemas.payment import PaymentResponse, PaymentSimulateRequest
from backend.services.payment_service import (
    PAYMENT_FAILED,
    PAYMENT_SUCCEEDED,
    PaymentConflictError,
    PaymentForbiddenError,
    PaymentNotFoundError,
    PaymentValidationError,
    simulate_payment,
)

router = APIRouter(tags=["Simulated Payments"])


def _to_response(db: Session, payment: Payment) -> PaymentResponse:
    res = db.scalar(select(Reservation).where(Reservation.id == payment.reservation_id))
    res_status = res.status if res is not None else "unknown"
    outcome = PAYMENT_SUCCEEDED if payment.status == PAYMENT_SUCCEEDED else PAYMENT_FAILED
    return PaymentResponse(
        id=payment.id,
        reservation_id=payment.reservation_id,
        reservation_status=res_status,
        idempotency_key=payment.idempotency_key,
        simulation_mode=payment.simulation_mode,
        simulated_outcome=outcome,
        amount_usd=payment.amount_usd,
        status=payment.status,
        created_at=payment.created_at,
    )


def _map_payment_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PaymentNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, PaymentForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, PaymentValidationError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, PaymentConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Simulated payment error.")


@router.post("/api/v1/payments/simulate", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def simulate_payment_endpoint(
    payload: PaymentSimulateRequest,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentResponse:
    effective_key = idempotency_header or payload.idempotency_key
    try:
        payment = simulate_payment(
            db,
            current_user=current_user,
            reservation_id=payload.reservation_id,
            simulated_outcome=payload.simulated_outcome,
            idempotency_key=effective_key,
        )
    except Exception as exc:
        raise _map_payment_error(exc) from exc
    return _to_response(db, payment)