from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.db.models import Payment, Reservation, Ticket, User
from backend.services.audit_service import record_audit_event
from backend.services.reservation_service import (
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_PENDING,
)
from backend.services.ticket_service import (
    TicketServiceError,
    issue_tickets_for_confirmed_reservation,
)

STATUS_CONFIRMED = "confirmed"
PAYMENT_INITIATED = "initiated"
PAYMENT_SUCCEEDED = "succeeded"
PAYMENT_FAILED = "failed"


class PaymentError(Exception):
    """Base exception for simulated payment processing."""


class PaymentNotFoundError(PaymentError):
    pass


class PaymentForbiddenError(PaymentError):
    pass


class PaymentValidationError(PaymentError):
    pass


class PaymentConflictError(PaymentError):
    pass


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bool(bind is not None and bind.dialect.name == "postgresql")


def _lock_reservation(db: Session, reservation_id: int) -> Reservation | None:
    stmt = select(Reservation).where(Reservation.id == reservation_id)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _compute_payment_hash(
    *,
    purchaser_user_id: int,
    reservation_id: int,
    simulated_outcome: str,
) -> str:
    canonical = json.dumps(
        {
            "purchaser_user_id": purchaser_user_id,
            "reservation_id": reservation_id,
            "simulated_outcome": simulated_outcome,
            "simulation_mode": "simulated_only",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _scoped_idempotency_key(user_id: int, raw_key: str) -> str:
    digest = hashlib.sha256(f"{user_id}:{raw_key}".encode("utf-8")).hexdigest()
    return f"simpay_{digest[:48]}"


def simulate_payment(
    db: Session,
    *,
    current_user: User,
    reservation_id: int,
    simulated_outcome: str = "succeeded",
    idempotency_key: str | None = None,
) -> Payment:
    if simulated_outcome not in (PAYMENT_SUCCEEDED, PAYMENT_FAILED):
        raise PaymentValidationError("Unsupported simulated payment outcome.")

    effective_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    stored_key = (
        _scoped_idempotency_key(current_user.id, effective_key)
        if effective_key
        else f"simpay_auto_{uuid4().hex}"
    )

    reservation = _lock_reservation(db, reservation_id)
    if reservation is None:
        raise PaymentNotFoundError("Reservation not found.")

    if reservation.purchaser_user_id != current_user.id:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="payment_rejected",
            details={
                "reason": "not_reservation_owner",
                "simulation_mode": "simulated_only",
            },
        )
        db.commit()
        raise PaymentForbiddenError("Only the reservation owner can initiate simulated payment.")

    request_hash = _compute_payment_hash(
        purchaser_user_id=reservation.purchaser_user_id,
        reservation_id=reservation.id,
        simulated_outcome=simulated_outcome,
    )

    if effective_key:
        existing_payment = db.scalar(
            select(Payment).where(Payment.idempotency_key == stored_key)
        )
        if existing_payment is not None:
            expected_hash = _compute_payment_hash(
                purchaser_user_id=reservation.purchaser_user_id,
                reservation_id=existing_payment.reservation_id,
                simulated_outcome=(
                    PAYMENT_SUCCEEDED if existing_payment.status == PAYMENT_SUCCEEDED else PAYMENT_FAILED
                ),
            )
            if existing_payment.reservation_id != reservation.id or expected_hash != request_hash:
                record_audit_event(
                    db,
                    actor_user_id=current_user.id,
                    entity_type="reservation",
                    entity_id=reservation.id,
                    action="payment_rejected",
                    details={
                        "reason": "idempotency_payload_conflict",
                        "simulation_mode": "simulated_only",
                    },
                )
                db.commit()
                raise PaymentConflictError(
                    "Idempotency key was already used with a different payment request."
                )
            if existing_payment.status == PAYMENT_SUCCEEDED and reservation.status == STATUS_CONFIRMED:
                issue_tickets_for_confirmed_reservation(
                    db,
                    reservation=reservation,
                    actor_user_id=current_user.id,
                )
                db.commit()
            return existing_payment

    now_utc = _as_utc(utc_now())
    if reservation.status == STATUS_PENDING and _as_utc(reservation.expires_at) <= now_utc:
        reservation.status = STATUS_EXPIRED
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="reservation_expired_on_payment_attempt",
            details={"simulation_mode": "simulated_only"},
        )
        db.commit()
        raise PaymentConflictError("Reservation has expired and cannot be paid.")

    if reservation.status == STATUS_CONFIRMED:
        existing_succeeded = db.scalar(
            select(Payment).where(
                Payment.reservation_id == reservation.id,
                Payment.status == PAYMENT_SUCCEEDED,
            )
        )
        if existing_succeeded is not None and not effective_key:
            has_ticket = db.scalar(select(Ticket.id).where(Ticket.match_id == reservation.match_id))
            if has_ticket is not None:
                return existing_succeeded
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="payment_rejected",
            details={
                "reason": "reservation_already_confirmed",
                "simulation_mode": "simulated_only",
            },
        )
        db.commit()
        raise PaymentConflictError("Reservation is already confirmed.")

    if reservation.status in (STATUS_CANCELLED, STATUS_EXPIRED):
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="payment_rejected",
            details={
                "reason": f"reservation_{reservation.status}",
                "simulation_mode": "simulated_only",
            },
        )
        db.commit()
        raise PaymentConflictError(
            f"Reservation with status '{reservation.status}' cannot be paid."
        )

    if reservation.status != STATUS_PENDING:
        raise PaymentConflictError(
            f"Reservation in status '{reservation.status}' is not eligible for payment."
        )

    existing_succeeded = db.scalar(
        select(Payment).where(
            Payment.reservation_id == reservation.id,
            Payment.status == PAYMENT_SUCCEEDED,
        )
    )
    if existing_succeeded is not None:
        raise PaymentConflictError("Reservation already has a succeeded simulated payment.")

    server_amount = Decimal(str(reservation.total_amount_usd))

    try:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="payment_initiated",
            details={
                "simulated_outcome": simulated_outcome,
                "amount_usd": str(server_amount),
                "simulation_mode": "simulated_only",
            },
        )

        if simulated_outcome == PAYMENT_FAILED:
            failed_payment = Payment(
                reservation_id=reservation.id,
                idempotency_key=stored_key,
                simulation_mode="simulated_only",
                amount_usd=server_amount,
                status=PAYMENT_FAILED,
            )
            db.add(failed_payment)
            db.flush()

            record_audit_event(
                db,
                actor_user_id=current_user.id,
                entity_type="payment",
                entity_id=failed_payment.id,
                action="payment_failed",
                details={
                    "reservation_id": reservation.id,
                    "reservation_status": reservation.status,
                    "amount_usd": str(server_amount),
                    "simulation_mode": "simulated_only",
                },
            )
            db.commit()
            db.refresh(failed_payment)
            return failed_payment

        succeeded_payment = Payment(
            reservation_id=reservation.id,
            idempotency_key=stored_key,
            simulation_mode="simulated_only",
            amount_usd=server_amount,
            status=PAYMENT_SUCCEEDED,
        )
        db.add(succeeded_payment)
        db.flush()

        reservation.status = STATUS_CONFIRMED
        issue_tickets_for_confirmed_reservation(
            db,
            reservation=reservation,
            actor_user_id=current_user.id,
        )

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="payment",
            entity_id=succeeded_payment.id,
            action="payment_succeeded",
            details={
                "reservation_id": reservation.id,
                "reservation_status": reservation.status,
                "amount_usd": str(server_amount),
                "simulation_mode": "simulated_only",
            },
        )
        db.commit()
    except TicketServiceError as exc:
        db.rollback()
        raise PaymentConflictError(str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        if effective_key:
            raced = db.scalar(select(Payment).where(Payment.idempotency_key == stored_key))
            if raced is not None:
                expected_hash = _compute_payment_hash(
                    purchaser_user_id=current_user.id,
                    reservation_id=raced.reservation_id,
                    simulated_outcome=(
                        PAYMENT_SUCCEEDED if raced.status == PAYMENT_SUCCEEDED else PAYMENT_FAILED
                    ),
                )
                if raced.reservation_id != reservation.id or expected_hash != request_hash:
                    raise PaymentConflictError(
                        "Idempotency key was already used with a different payment request."
                    ) from exc
                return raced
        raise PaymentConflictError(
            "Concurrent payment or ticket issuance conflicted with existing state."
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(succeeded_payment)
    return succeeded_payment