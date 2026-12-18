from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.db.models import (
    AttendeeProfile,
    IdentityMatchClaim,
    Match,
    Reservation,
    ReservationAttendee,
    ReservationIdempotencyKey,
    TicketCategory,
    TicketInventory,
    User,
)
from backend.schemas.reservation import ReservationAttendeeInput
from backend.services.audit_service import record_audit_event
from backend.services.identity_claim_service import (
    has_conflicting_ticket_for_match,
    has_valid_verified_identity,
)

STATUS_PENDING = "pending_payment"
STATUS_CANCELLED = "cancelled"
STATUS_EXPIRED = "expired"


class ReservationError(Exception):
    """Base domain exception for reservation operations."""


class ReservationNotFoundError(ReservationError):
    pass


class ReservationForbiddenError(ReservationError):
    pass


class ReservationValidationError(ReservationError):
    pass


class ReservationConflictError(ReservationError):
    pass


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_reservation_ttl_minutes() -> int:
    raw = os.getenv("MIDAAN_RESERVATION_TTL_MINUTES", "15")
    try:
        val = int(raw)
        return val if val > 0 else 15
    except ValueError:
        return 15


def _compute_payload_hash(match_id: int, items: list[ReservationAttendeeInput]) -> str:
    canonical = json.dumps(
        {
            "match_id": match_id,
            "items": [
                {"attendee_profile_id": i.attendee_profile_id, "category_id": i.category_id}
                for i in items
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bool(bind is not None and bind.dialect.name == "postgresql")


def _lock_reservation_row(db: Session, reservation_id: int) -> Reservation | None:
    stmt = select(Reservation).where(Reservation.id == reservation_id)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _lock_inventory_row(db: Session, match_id: int, category_id: int) -> TicketInventory | None:
    stmt = select(TicketInventory).where(
        TicketInventory.match_id == match_id,
        TicketInventory.category_id == category_id,
    )
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _release_claims_for_reservation(
    db: Session,
    *,
    reservation: Reservation,
    actor_user_id: int | None,
    reason: str,
    now_utc: datetime,
) -> int:
    active_claims = db.scalars(
        select(IdentityMatchClaim).where(
            IdentityMatchClaim.reservation_id == reservation.id,
            IdentityMatchClaim.status == "active",
        )
    ).all()
    released_count = 0
    for claim in active_claims:
        claim.status = "released"
        claim.released_at = now_utc
        released_count += 1
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=claim.id,
            action="claim_released",
            details={
                "attendee_profile_id": claim.attendee_profile_id,
                "match_id": claim.match_id,
                "reservation_id": reservation.id,
                "reason": reason,
            },
        )
    return released_count


def _restore_inventory_atomically(
    db: Session,
    *,
    reservation: Reservation,
    actor_user_id: int | None,
    reason: str,
) -> bool:
    if reservation.status not in (STATUS_CANCELLED, STATUS_EXPIRED):
        return False
    if reservation.inventory_restored:
        return False

    res_items = db.scalars(
        select(ReservationAttendee).where(ReservationAttendee.reservation_id == reservation.id)
    ).all()
    counts_by_cat = Counter(item.category_id for item in res_items)
    for category_id, qty in counts_by_cat.items():
        inv = _lock_inventory_row(db, reservation.match_id, category_id)
        if inv is not None:
            inv.available_count = min(inv.total_allocatable, inv.available_count + qty)
            inv.version = (inv.version or 1) + 1

    reservation.inventory_restored = True
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        entity_type="reservation",
        entity_id=reservation.id,
        action="inventory_restored",
        details={
            "match_id": reservation.match_id,
            "restored_items": len(res_items),
            "reason": reason,
        },
    )
    return True


def create_reservation(
    db: Session,
    *,
    current_user: User,
    match_id: int,
    items: list[ReservationAttendeeInput],
    idempotency_key: str | None = None,
) -> Reservation:
    if not items:
        raise ReservationValidationError("At least one attendee item is required.")
    if len(items) > 8:
        raise ReservationValidationError("Reservation cannot exceed 8 tickets per order.")

    payload_hash = _compute_payload_hash(match_id, items)

    if idempotency_key:
        idem_rec = db.scalar(
            select(ReservationIdempotencyKey).where(
                ReservationIdempotencyKey.user_id == current_user.id,
                ReservationIdempotencyKey.idempotency_key == idempotency_key,
            )
        )
        if idem_rec is not None:
            if idem_rec.request_hash != payload_hash:
                raise ReservationConflictError(
                    "Idempotency key was already used with a different reservation payload."
                )
            existing_res = db.scalar(
                select(Reservation).where(Reservation.id == idem_rec.reservation_id)
            )
            if existing_res is not None:
                return existing_res

    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise ReservationNotFoundError("Match not found.")

    seen_attendees: set[int] = set()
    category_counts: Counter[int] = Counter()
    resolved_pairs: list[tuple[AttendeeProfile, TicketCategory]] = []

    for item in items:
        if item.attendee_profile_id in seen_attendees:
            raise ReservationValidationError("Duplicate attendee in reservation items.")
        seen_attendees.add(item.attendee_profile_id)

        attendee = db.scalar(
            select(AttendeeProfile).where(AttendeeProfile.id == item.attendee_profile_id)
        )
        if attendee is None:
            raise ReservationNotFoundError(
                f"Attendee profile {item.attendee_profile_id} not found."
            )
        if current_user.role != "admin" and attendee.user_id != current_user.id:
            raise ReservationForbiddenError(
                f"Attendee profile {item.attendee_profile_id} does not belong to the authenticated user."
            )

        if not has_valid_verified_identity(db, attendee.id):
            raise ReservationValidationError(
                f"Attendee profile {item.attendee_profile_id} does not have a valid verified identity."
            )

        if has_conflicting_ticket_for_match(db, attendee.id, match.id):
            raise ReservationConflictError(
                f"Attendee profile {item.attendee_profile_id} already holds an active or reserved ticket for this match."
            )

        active_claim = db.scalar(
            select(IdentityMatchClaim.id).where(
                IdentityMatchClaim.attendee_profile_id == attendee.id,
                IdentityMatchClaim.match_id == match.id,
                IdentityMatchClaim.status == "active",
            )
        )
        if active_claim is not None:
            raise ReservationConflictError(
                f"Attendee profile {item.attendee_profile_id} already has an active claim for this match."
            )

        category = db.scalar(
            select(TicketCategory).where(
                TicketCategory.id == item.category_id,
                TicketCategory.match_id == match.id,
            )
        )
        if category is None:
            raise ReservationValidationError(
                f"Ticket category {item.category_id} is not valid for match {match.id}."
            )

        category_counts[category.id] += 1
        resolved_pairs.append((attendee, category))

    try:
        for category_id, qty in category_counts.items():
            inv = _lock_inventory_row(db, match.id, category_id)
            if inv is None or inv.available_count < qty:
                raise ReservationConflictError(
                    f"Insufficient available inventory for ticket category {category_id}."
                )
            inv.available_count = inv.available_count - qty
            inv.version = (inv.version or 1) + 1

        total_amount = sum(
            (Decimal(str(cat.demo_price_usd)) for _, cat in resolved_pairs),
            Decimal("0.00"),
        )
        now_utc = utc_now()
        expires_at = now_utc + timedelta(minutes=get_reservation_ttl_minutes())

        reservation = Reservation(
            purchaser_user_id=current_user.id,
            match_id=match.id,
            status=STATUS_PENDING,
            total_amount_usd=total_amount,
            expires_at=expires_at,
            inventory_restored=False,
        )
        db.add(reservation)
        db.flush()

        for attendee, category in resolved_pairs:
            ra = ReservationAttendee(
                reservation_id=reservation.id,
                category_id=category.id,
                attendee_profile_id=attendee.id,
                unit_price_usd=Decimal(str(category.demo_price_usd)),
                status="reserved",
            )
            db.add(ra)

            claim = IdentityMatchClaim(
                attendee_profile_id=attendee.id,
                match_id=match.id,
                reservation_id=reservation.id,
                status="active",
                released_at=None,
            )
            db.add(claim)

        db.flush()

        if idempotency_key:
            db.add(
                ReservationIdempotencyKey(
                    user_id=current_user.id,
                    idempotency_key=idempotency_key,
                    request_hash=payload_hash,
                    reservation_id=reservation.id,
                )
            )

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="reservation_created",
            details={
                "match_id": match.id,
                "item_count": len(resolved_pairs),
                "total_amount_usd": str(total_amount),
                "status": STATUS_PENDING,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if idempotency_key:
            raced = db.scalar(
                select(ReservationIdempotencyKey).where(
                    ReservationIdempotencyKey.user_id == current_user.id,
                    ReservationIdempotencyKey.idempotency_key == idempotency_key,
                )
            )
            if raced is not None:
                if raced.request_hash != payload_hash:
                    raise ReservationConflictError(
                        "Idempotency key was already used with a different reservation payload."
                    ) from exc
                existing_res = db.scalar(
                    select(Reservation).where(Reservation.id == raced.reservation_id)
                )
                if existing_res is not None:
                    return existing_res
        raise ReservationConflictError(
            "Reservation conflicted with an existing active claim, idempotency key, or inventory update."
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(reservation)
    return reservation


def cancel_reservation(
    db: Session,
    *,
    reservation_id: int,
    current_user: User,
) -> Reservation:
    reservation = _lock_reservation_row(db, reservation_id)
    if reservation is None:
        raise ReservationNotFoundError("Reservation not found.")
    if current_user.role != "admin" and reservation.purchaser_user_id != current_user.id:
        raise ReservationForbiddenError("You are not authorized to cancel this reservation.")

    if reservation.status != STATUS_PENDING:
        db.rollback()
        return reservation

    now_utc = utc_now()
    try:
        reservation.status = STATUS_CANCELLED

        for ra in db.scalars(
            select(ReservationAttendee).where(ReservationAttendee.reservation_id == reservation.id)
        ).all():
            if ra.status == "reserved":
                ra.status = "cancelled"

        _release_claims_for_reservation(
            db,
            reservation=reservation,
            actor_user_id=current_user.id,
            reason="reservation_cancelled",
            now_utc=now_utc,
        )
        _restore_inventory_atomically(
            db,
            reservation=reservation,
            actor_user_id=current_user.id,
            reason="reservation_cancelled",
        )
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="reservation",
            entity_id=reservation.id,
            action="reservation_cancelled",
            details={"match_id": reservation.match_id},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(reservation)
    return reservation


def expire_overdue_reservations(
    db: Session,
    *,
    as_of: datetime | None = None,
    actor_user_id: int | None = None,
) -> int:
    cutoff = _as_utc(as_of) if as_of is not None else _as_utc(utc_now())
    overdue_ids = db.scalars(
        select(Reservation.id).where(
            Reservation.status == STATUS_PENDING,
            Reservation.expires_at <= cutoff,
        )
    ).all()

    expired_count = 0
    for res_id in overdue_ids:
        reservation = _lock_reservation_row(db, res_id)
        if reservation is None or reservation.status != STATUS_PENDING:
            db.rollback()
            continue
        if _as_utc(reservation.expires_at) > cutoff:
            db.rollback()
            continue

        try:
            reservation.status = STATUS_EXPIRED
            for ra in db.scalars(
                select(ReservationAttendee).where(ReservationAttendee.reservation_id == reservation.id)
            ).all():
                if ra.status == "reserved":
                    ra.status = "cancelled"

            _release_claims_for_reservation(
                db,
                reservation=reservation,
                actor_user_id=actor_user_id,
                reason="reservation_expired",
                now_utc=cutoff,
            )
            _restore_inventory_atomically(
                db,
                reservation=reservation,
                actor_user_id=actor_user_id,
                reason="reservation_expired",
            )
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                entity_type="reservation",
                entity_id=reservation.id,
                action="reservation_expired",
                details={"match_id": reservation.match_id},
            )
            db.commit()
            expired_count += 1
        except Exception:
            db.rollback()
            raise

    return expired_count