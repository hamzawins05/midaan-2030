from __future__ import annotations

from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.db.models import (
    AttendeeProfile,
    IdentityMatchClaim,
    IdentityVerification,
    Match,
    Ticket,
)
from backend.services.audit_service import record_audit_event


class ClaimServiceError(Exception):
    """Base domain error for identity-match claim operations."""


class ClaimNotFoundError(ClaimServiceError):
    pass


class ClaimEligibilityError(ClaimServiceError):
    pass


class DuplicateClaimError(ClaimServiceError):
    pass


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def has_valid_verified_identity(db: Session, attendee_profile_id: int) -> bool:
    now_utc = _as_utc(utc_now())
    latest = db.scalar(
        select(IdentityVerification)
        .where(IdentityVerification.attendee_profile_id == attendee_profile_id)
        .order_by(IdentityVerification.id.desc())
    )
    if latest is None or latest.status != "verified" or latest.verified_at is None:
        return False
    if latest.expires_at is not None and _as_utc(latest.expires_at) <= now_utc:
        return False
    return True


def has_conflicting_ticket_for_match(db: Session, attendee_profile_id: int, match_id: int) -> bool:
    blocking_statuses = ("reserved", "active")
    existing_ticket = db.scalar(
        select(Ticket.id).where(
            Ticket.attendee_profile_id == attendee_profile_id,
            Ticket.match_id == match_id,
            Ticket.status.in_(blocking_statuses),
        )
    )
    return existing_ticket is not None


def acquire_identity_match_claim(
    db: Session,
    *,
    attendee_profile_id: int,
    match_id: int,
    reservation_id: int | None = None,
    actor_user_id: int | None = None,
) -> IdentityMatchClaim:
    attendee = db.scalar(select(AttendeeProfile).where(AttendeeProfile.id == attendee_profile_id))
    if attendee is None:
        raise ClaimNotFoundError("Attendee profile not found.")

    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise ClaimNotFoundError("Match not found.")

    if not has_valid_verified_identity(db, attendee_profile_id):
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=f"{attendee_profile_id}:{match_id}",
            action="claim_rejected_unverified",
            details={"attendee_profile_id": attendee_profile_id, "match_id": match_id},
        )
        db.commit()
        raise ClaimEligibilityError(
            "Attendee must have a valid, non-expired verified identity before acquiring a match claim."
        )

    if has_conflicting_ticket_for_match(db, attendee_profile_id, match_id):
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=f"{attendee_profile_id}:{match_id}",
            action="claim_rejected_duplicate_ticket",
            details={"attendee_profile_id": attendee_profile_id, "match_id": match_id},
        )
        db.commit()
        raise DuplicateClaimError(
            "Attendee already holds an active or reserved ticket for this match."
        )

    existing_claim = db.scalar(
        select(IdentityMatchClaim).where(
            IdentityMatchClaim.attendee_profile_id == attendee_profile_id,
            IdentityMatchClaim.match_id == match_id,
        )
    )
    if existing_claim is not None:
        if existing_claim.status == "active":
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                entity_type="identity_match_claim",
                entity_id=existing_claim.id,
                action="duplicate_claim_rejected",
                details={"attendee_profile_id": attendee_profile_id, "match_id": match_id},
            )
            db.commit()
            raise DuplicateClaimError(
                "An active identity-match claim already exists for this attendee and match."
            )

        existing_claim.status = "active"
        existing_claim.released_at = None
        if reservation_id is not None:
            existing_claim.reservation_id = reservation_id
        try:
            db.flush()
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                entity_type="identity_match_claim",
                entity_id=existing_claim.id,
                action="claim_reacquired",
                details={
                    "attendee_profile_id": attendee_profile_id,
                    "match_id": match_id,
                    "reservation_id": reservation_id,
                },
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise DuplicateClaimError(
                "Duplicate active identity-match claim rejected by database constraint."
            ) from exc
        db.refresh(existing_claim)
        return existing_claim

    claim = IdentityMatchClaim(
        attendee_profile_id=attendee_profile_id,
        match_id=match_id,
        reservation_id=reservation_id,
        status="active",
        released_at=None,
    )
    db.add(claim)
    try:
        db.flush()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=claim.id,
            action="claim_acquired",
            details={
                "attendee_profile_id": attendee_profile_id,
                "match_id": match_id,
                "reservation_id": reservation_id,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        try:
            record_audit_event(
                db,
                actor_user_id=actor_user_id,
                entity_type="identity_match_claim",
                entity_id=f"{attendee_profile_id}:{match_id}",
                action="duplicate_claim_rejected",
                details={"attendee_profile_id": attendee_profile_id, "match_id": match_id},
            )
            db.commit()
        except Exception:
            db.rollback()
        raise DuplicateClaimError(
            "Duplicate active identity-match claim rejected by database constraint."
        ) from exc

    db.refresh(claim)
    return claim


def release_identity_match_claim(
    db: Session,
    *,
    claim_id: int,
    actor_user_id: int | None = None,
    reason: str = "reservation_released",
) -> IdentityMatchClaim:
    claim = db.scalar(select(IdentityMatchClaim).where(IdentityMatchClaim.id == claim_id))
    if claim is None:
        raise ClaimNotFoundError("Identity-match claim not found.")

    if claim.status == "active":
        claim.status = "released"
        claim.released_at = utc_now()
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="identity_match_claim",
            entity_id=claim.id,
            action="claim_released",
            details={
                "attendee_profile_id": claim.attendee_profile_id,
                "match_id": claim.match_id,
                "reason": reason,
            },
        )
        db.commit()
        db.refresh(claim)
    return claim


def transition_claim_for_transfer(
    db: Session,
    *,
    from_attendee_id: int,
    to_attendee_id: int,
    match_id: int,
    reservation_id: int | None = None,
    actor_user_id: int | None = None,
) -> IdentityMatchClaim:
    if from_attendee_id == to_attendee_id:
        raise ClaimEligibilityError("Transfer recipient must differ from current attendee.")

    source_claim = db.scalar(
        select(IdentityMatchClaim).where(
            IdentityMatchClaim.attendee_profile_id == from_attendee_id,
            IdentityMatchClaim.match_id == match_id,
            IdentityMatchClaim.status == "active",
        )
    )
    if source_claim is not None:
        source_claim.status = "released"
        source_claim.released_at = utc_now()

    return acquire_identity_match_claim(
        db,
        attendee_profile_id=to_attendee_id,
        match_id=match_id,
        reservation_id=reservation_id,
        actor_user_id=actor_user_id,
    )