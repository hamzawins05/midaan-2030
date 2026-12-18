from __future__ import annotations

from decimal import Decimal
import hashlib
import json

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.db.models import (
    AttendeeProfile,
    IdentityMatchClaim,
    Payment,
    Refund,
    Reservation,
    ReservationAttendee,
    Ticket,
    TicketInventory,
    TicketTransfer,
    User,
)
from backend.services.audit_service import record_audit_event
from backend.services.return_policy import (
    ReturnPolicyConfigurationError,
    calculate_simulated_refund_amount,
    get_active_return_policy,
)
from backend.services.ticket_service import can_user_access_ticket

STATUS_CONFIRMED = "confirmed"
STATUS_PARTIALLY_REFUNDED = "partially_refunded"
STATUS_REFUNDED = "refunded"
PAYMENT_SUCCEEDED = "succeeded"
TICKET_ACTIVE = "active"
TICKET_RETURNED = "returned"
REFUND_PROCESSED = "processed"


class ReturnError(Exception):
    """Base exception for ticket return and simulated refund operations."""


class ReturnNotFoundError(ReturnError):
    pass


class ReturnForbiddenError(ReturnError):
    pass


class ReturnEligibilityError(ReturnError):
    pass


class ReturnConflictError(ReturnError):
    pass


class ReturnConfigurationError(ReturnError):
    pass


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bool(bind is not None and bind.dialect.name == "postgresql")


def _scoped_return_key(*, user_id: int, ticket_id: int, raw_key: str) -> str:
    digest = hashlib.sha256(f"{user_id}:{ticket_id}:{raw_key}".encode("utf-8")).hexdigest()
    return f"ret_{digest[:48]}"


def _compute_return_request_hash(*, user_id: int, ticket_id: int, reason: str | None) -> str:
    canonical = json.dumps(
        {
            "user_id": user_id,
            "ticket_id": ticket_id,
            "reason": (reason.strip() if reason and reason.strip() else None),
            "simulation_mode": "simulated_only",
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _lock_ticket(db: Session, ticket_id: int) -> Ticket | None:
    stmt = select(Ticket).where(Ticket.id == ticket_id)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _lock_reservation(db: Session, reservation_id: int) -> Reservation | None:
    stmt = select(Reservation).where(Reservation.id == reservation_id)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _lock_inventory(db: Session, match_id: int, category_id: int) -> TicketInventory | None:
    stmt = select(TicketInventory).where(
        TicketInventory.match_id == match_id,
        TicketInventory.category_id == category_id,
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _reject_return_with_audit(
    db: Session,
    *,
    actor_user_id: int,
    ticket_id: int | str,
    reason_code: str,
    exc: ReturnError,
) -> None:
    try:
        if db.in_transaction():
            db.rollback()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="ticket",
            entity_id=ticket_id,
            action="ticket_return_rejected",
            details={
                "reason_code": reason_code,
                "simulation_mode": "simulated_only",
            },
        )
        db.commit()
    except Exception:
        db.rollback()
    raise exc


def _sync_reservation_and_payment_state(
    db: Session,
    *,
    reservation: Reservation,
    payment: Payment,
) -> None:
    all_attendees = db.scalars(
        select(ReservationAttendee).where(ReservationAttendee.reservation_id == reservation.id)
    ).all()
    if not all_attendees:
        return

    all_returned = all(ra.status == TICKET_RETURNED for ra in all_attendees)
    any_returned = any(ra.status == TICKET_RETURNED for ra in all_attendees)

    if all_returned:
        reservation.status = STATUS_REFUNDED
        payment.status = STATUS_REFUNDED
    elif any_returned:
        reservation.status = STATUS_PARTIALLY_REFUNDED
        payment.status = STATUS_PARTIALLY_REFUNDED


def _release_matching_identity_claim(
    db: Session,
    *,
    attendee_profile_id: int,
    match_id: int,
    reservation_id: int,
    actor_user_id: int,
    ticket_id: int,
) -> None:
    claim = db.scalar(
        select(IdentityMatchClaim).where(
            IdentityMatchClaim.attendee_profile_id == attendee_profile_id,
            IdentityMatchClaim.match_id == match_id,
            IdentityMatchClaim.reservation_id == reservation_id,
            IdentityMatchClaim.status == "active",
        )
    )
    if claim is not None:
        claim.status = "released"
        claim.released_at = utc_now()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=claim.id,
            action="claim_released",
            details={
                "attendee_profile_id": attendee_profile_id,
                "match_id": match_id,
                "reservation_id": reservation_id,
                "ticket_id": ticket_id,
                "reason": "ticket_returned",
            },
        )


def return_ticket_and_simulate_refund(
    db: Session,
    *,
    current_user: User,
    ticket_id: int,
    reason: str | None = None,
    idempotency_key: str | None = None,
) -> Refund:
    clean_reason = reason.strip() if reason and reason.strip() else None
    raw_key = idempotency_key.strip() if idempotency_key and idempotency_key.strip() else None
    request_hash = _compute_return_request_hash(
        user_id=current_user.id,
        ticket_id=ticket_id,
        reason=clean_reason,
    )

    try:
        policy = get_active_return_policy()
    except ReturnPolicyConfigurationError as exc:
        raise ReturnConfigurationError(str(exc)) from exc

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        entity_type="ticket",
        entity_id=ticket_id,
        action="ticket_return_requested",
        details={
            "policy_code": policy.policy_code,
            "simulation_mode": policy.simulation_mode,
        },
    )

    if raw_key:
        scoped_key = _scoped_return_key(
            user_id=current_user.id,
            ticket_id=ticket_id,
            raw_key=raw_key,
        )
        existing_by_key = db.scalar(
            select(Refund).where(Refund.return_operation_key == scoped_key)
        )
        if existing_by_key is not None:
            if existing_by_key.ticket_id != ticket_id:
                _reject_return_with_audit(
                    db,
                    actor_user_id=current_user.id,
                    ticket_id=ticket_id,
                    reason_code="idempotency_ticket_mismatch",
                    exc=ReturnConflictError(
                        "Idempotency key was already used for a different ticket."
                    ),
                )
            existing_reason = existing_by_key.reason.strip() if existing_by_key.reason else None
            prior_hash = _compute_return_request_hash(
                user_id=current_user.id,
                ticket_id=existing_by_key.ticket_id,
                reason=existing_reason,
            )
            if prior_hash != request_hash:
                _reject_return_with_audit(
                    db,
                    actor_user_id=current_user.id,
                    ticket_id=ticket_id,
                    reason_code="idempotency_payload_conflict",
                    exc=ReturnConflictError(
                        "Idempotency key was already used with a different return request."
                    ),
                )
            db.commit()
            return existing_by_key

    ticket = _lock_ticket(db, ticket_id)
    if ticket is None:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket_id,
            reason_code="ticket_not_found",
            exc=ReturnNotFoundError("Ticket not found."),
        )

    if not can_user_access_ticket(db, user=current_user, ticket=ticket):
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="forbidden_owner",
            exc=ReturnForbiddenError("You are not authorized to return this ticket."),
        )

    existing_refund = db.scalar(select(Refund).where(Refund.ticket_id == ticket.id))
    if existing_refund is not None:
        if raw_key:
            db.commit()
            return existing_refund
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="already_returned",
            exc=ReturnConflictError("Ticket has already been returned."),
        )

    if ticket.status == "used":
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="already_admitted",
            exc=ReturnEligibilityError("Admitted tickets cannot be returned."),
        )

    if ticket.status == TICKET_RETURNED:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="already_returned",
            exc=ReturnConflictError("Ticket has already been returned."),
        )

    transfer_record = db.scalar(
        select(TicketTransfer.id).where(
            TicketTransfer.ticket_id == ticket.id,
            TicketTransfer.status == "completed",
        )
    )
    if ticket.status == "transferred" or transfer_record is not None:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="ticket_transferred",
            exc=ReturnEligibilityError("Transferred tickets cannot be returned."),
        )

    if ticket.status != TICKET_ACTIVE or not ticket.qr_active:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="ticket_not_active",
            exc=ReturnEligibilityError("Only active tickets with an active QR credential can be returned."),
        )

    ra = db.scalar(
        select(ReservationAttendee).where(ReservationAttendee.id == ticket.reservation_attendee_id)
    )
    if ra is None:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="missing_reservation_attendee",
            exc=ReturnEligibilityError("Ticket is not linked to a valid reservation attendee."),
        )

    reservation = _lock_reservation(db, ra.reservation_id)
    if reservation is None or reservation.status not in (STATUS_CONFIRMED, STATUS_PARTIALLY_REFUNDED):
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="invalid_reservation_state",
            exc=ReturnEligibilityError("Ticket does not belong to a confirmed/refundable reservation."),
        )

    payment = db.scalar(
        select(Payment)
        .where(
            Payment.reservation_id == reservation.id,
            Payment.status.in_((PAYMENT_SUCCEEDED, STATUS_PARTIALLY_REFUNDED, STATUS_REFUNDED)),
        )
        .order_by(Payment.id.desc())
    )
    if payment is None:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="missing_succeeded_payment",
            exc=ReturnEligibilityError("No succeeded simulated payment found for this reservation."),
        )

    existing_refunds_for_payment = db.scalars(
        select(Refund).where(Refund.payment_id == payment.id)
    ).all()
    already_refunded_total = sum(
        (Decimal(str(r.refund_amount_usd)) for r in existing_refunds_for_payment),
        Decimal("0.00"),
    )
    remaining_payment_balance = Decimal(str(payment.amount_usd)) - already_refunded_total

    try:
        original_amt, refund_amt = calculate_simulated_refund_amount(
            original_ticket_amount_usd=Decimal(str(ra.unit_price_usd)),
            remaining_refundable_payment_usd=remaining_payment_balance,
            policy=policy,
        )
    except ValueError as exc:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="refund_calculation_ineligible",
            exc=ReturnEligibilityError(str(exc)),
        )

    inventory = _lock_inventory(db, ticket.match_id, ra.category_id)
    if inventory is None:
        _reject_return_with_audit(
            db,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
            reason_code="missing_inventory_row",
            exc=ReturnEligibilityError("Ticket inventory record not found for category and match."),
        )

    now_ts = utc_now()
    operation_key = (
        _scoped_return_key(user_id=current_user.id, ticket_id=ticket.id, raw_key=raw_key)
        if raw_key
        else f"ret_auto_{ticket.id}_{now_ts.strftime('%Y%m%d%H%M%S%f')}"
    )

    try:
        ticket.status = TICKET_RETURNED
        ticket.qr_active = False
        ra.status = TICKET_RETURNED

        if inventory.available_count < inventory.total_allocatable:
            inventory.available_count += 1

        _release_matching_identity_claim(
            db,
            attendee_profile_id=ticket.attendee_profile_id,
            match_id=ticket.match_id,
            reservation_id=reservation.id,
            actor_user_id=current_user.id,
            ticket_id=ticket.id,
        )

        _sync_reservation_and_payment_state(
            db,
            reservation=reservation,
            payment=payment,
        )

        refund_record = Refund(
            ticket_id=ticket.id,
            payment_id=payment.id,
            requested_by_user_id=current_user.id,
            return_operation_key=operation_key,
            policy_code=policy.policy_code,
            simulation_mode=policy.simulation_mode,
            currency=policy.currency,
            original_amount_usd=original_amt,
            refund_amount_usd=refund_amt,
            reason=clean_reason,
            processed_at=now_ts,
            status=REFUND_PROCESSED,
        )
        db.add(refund_record)
        db.flush()

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="ticket",
            entity_id=ticket.id,
            action="ticket_return_completed",
            details={
                "reservation_id": reservation.id,
                "reservation_status": reservation.status,
                "refund_id": refund_record.id,
                "policy_code": policy.policy_code,
                "simulation_mode": policy.simulation_mode,
            },
        )
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="refund",
            entity_id=refund_record.id,
            action="refund_simulated",
            details={
                "ticket_id": ticket.id,
                "payment_id": payment.id,
                "reservation_id": reservation.id,
                "original_amount_usd": str(original_amt),
                "refund_amount_usd": str(refund_amt),
                "currency": policy.currency,
                "policy_code": policy.policy_code,
                "simulation_mode": policy.simulation_mode,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if raw_key:
            raced_by_key = db.scalar(
                select(Refund).where(Refund.return_operation_key == operation_key)
            )
            if raced_by_key is not None:
                return raced_by_key
        raced_by_ticket = db.scalar(select(Refund).where(Refund.ticket_id == ticket.id))
        if raced_by_ticket is not None:
            raise ReturnConflictError("Ticket has already been returned.") from exc
        raise ReturnConflictError("Concurrent ticket return conflicted with existing state.") from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(refund_record)
    return refund_record


def can_user_access_refund(db: Session, *, user: User, refund: Refund) -> bool:
    if user.role == "admin":
        return True
    if refund.requested_by_user_id is not None and refund.requested_by_user_id == user.id:
        return True
    ticket = db.scalar(select(Ticket).where(Ticket.id == refund.ticket_id))
    if ticket is not None and can_user_access_ticket(db, user=user, ticket=ticket):
        return True
    payment = db.scalar(select(Payment).where(Payment.id == refund.payment_id))
    if payment is not None:
        res = db.scalar(select(Reservation).where(Reservation.id == payment.reservation_id))
        if res is not None and res.purchaser_user_id == user.id:
            return True
    return False


def get_return_for_ticket(db: Session, *, current_user: User, ticket_id: int) -> Refund:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
    if ticket is None:
        raise ReturnNotFoundError("Ticket not found.")
    if not can_user_access_ticket(db, user=current_user, ticket=ticket):
        raise ReturnForbiddenError("You are not authorized to view this ticket's return record.")
    refund = db.scalar(select(Refund).where(Refund.ticket_id == ticket.id))
    if refund is None:
        raise ReturnNotFoundError("No return/refund record exists for this ticket.")
    return refund


def list_accessible_returns(db: Session, *, current_user: User) -> list[Refund]:
    all_refunds = db.scalars(select(Refund).order_by(Refund.id.asc())).all()
    if current_user.role == "admin":
        return list(all_refunds)
    return [r for r in all_refunds if can_user_access_refund(db, user=current_user, refund=r)]


def get_authorized_return(db: Session, *, current_user: User, return_id: int) -> Refund:
    refund = db.scalar(select(Refund).where(Refund.id == return_id))
    if refund is None:
        raise ReturnNotFoundError("Return/refund record not found.")
    if not can_user_access_refund(db, user=current_user, refund=refund):
        raise ReturnForbiddenError("You are not authorized to access this return/refund record.")
    return refund


def serialize_return(db: Session, refund: Refund) -> dict:
    ticket = db.scalar(select(Ticket).where(Ticket.id == refund.ticket_id))
    payment = db.scalar(select(Payment).where(Payment.id == refund.payment_id))
    reservation = (
        db.scalar(select(Reservation).where(Reservation.id == payment.reservation_id))
        if payment is not None
        else None
    )
    return {
        "id": refund.id,
        "ticket_id": refund.ticket_id,
        "ticket_code": ticket.ticket_code if ticket is not None else f"TKT-{refund.ticket_id}",
        "ticket_status": ticket.status if ticket is not None else TICKET_RETURNED,
        "qr_active": ticket.qr_active if ticket is not None else False,
        "reservation_id": reservation.id if reservation is not None else 0,
        "reservation_status": reservation.status if reservation is not None else "unknown",
        "payment_id": refund.payment_id,
        "payment_status": payment.status if payment is not None else "unknown",
        "policy_code": refund.policy_code,
        "original_amount_usd": refund.original_amount_usd,
        "refund_amount_usd": refund.refund_amount_usd,
        "currency": refund.currency,
        "simulation_mode": refund.simulation_mode,
        "is_simulated_refund": True,
        "refund_status": refund.status,
        "reason": refund.reason,
        "created_at": refund.created_at,
        "processed_at": refund.processed_at,
    }