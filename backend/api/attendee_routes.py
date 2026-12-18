from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import AttendeeProfile, IdentityVerification, User
from backend.schemas.attendee import (
    AttendeeCreateRequest,
    AttendeeListResponse,
    AttendeeResponse,
    AttendeeUpdateRequest,
    SimulatedVerifyRequest,
)
from backend.services.audit_service import record_audit_event
from backend.services.identity_service import (
    IdentityConfigurationError,
    compute_identity_fingerprint,
)
from backend.services.verification_provider import SimulatedIdentityVerificationProvider

router = APIRouter(tags=["Attendee Identity & Verification"])
_verification_provider = SimulatedIdentityVerificationProvider()


def _serialize_attendee(db: Session, attendee: AttendeeProfile) -> AttendeeResponse:
    latest_ver = db.scalar(
        select(IdentityVerification)
        .where(IdentityVerification.attendee_profile_id == attendee.id)
        .order_by(IdentityVerification.id.desc())
    )
    return AttendeeResponse(
        id=attendee.id,
        owner_user_id=attendee.user_id,
        full_name=attendee.full_name,
        nationality_code=attendee.nationality_code,
        verification_status=latest_ver.status if latest_ver else "pending",
        verified_at=latest_ver.verified_at if latest_ver else None,
        verification_expires_at=latest_ver.expires_at if latest_ver else None,
        created_at=attendee.created_at,
    )


def _get_authorized_attendee(db: Session, attendee_id: int, current_user: User) -> AttendeeProfile:
    attendee = db.scalar(select(AttendeeProfile).where(AttendeeProfile.id == attendee_id))
    if attendee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendee profile not found.")
    if current_user.role != "admin" and attendee.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access or manage this attendee profile.",
        )
    return attendee


@router.post("/api/v1/attendees", response_model=AttendeeResponse, status_code=status.HTTP_201_CREATED)
def create_attendee_profile(
    payload: AttendeeCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendeeResponse:
    try:
        fingerprint = compute_identity_fingerprint(
            raw_identifier=payload.identity_document_ref,
            nationality_code=payload.nationality_code,
            document_type=payload.document_type,
        )
    except IdentityConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    duplicate = db.scalar(
        select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fingerprint)
    )
    if duplicate is not None:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="attendee_profile",
            entity_id=duplicate.id,
            action="duplicate_identity_rejected",
            details={"nationality_code": payload.nationality_code.strip().upper()},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An attendee profile with this identity already exists.",
        )

    try:
        attendee = AttendeeProfile(
            user_id=current_user.id,
            full_name=payload.full_name.strip(),
            nationality_code=payload.nationality_code.strip().upper(),
            identity_hmac_hash=fingerprint,
        )
        db.add(attendee)
        db.flush()

        sim_result = _verification_provider.evaluate(
            attendee_profile_id=attendee.id,
            simulated_outcome="pending",
            expires_in_minutes=None,
        )
        ver = IdentityVerification(
            attendee_profile_id=attendee.id,
            provider_ref_token=sim_result.provider_ref_token,
            status=sim_result.status,
            verified_at=sim_result.verified_at,
            expires_at=sim_result.expires_at,
        )
        db.add(ver)
        db.flush()

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="attendee_profile",
            entity_id=attendee.id,
            action="attendee_profile_created",
            details={
                "nationality_code": attendee.nationality_code,
                "verification_status": ver.status,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An attendee profile with this identity already exists.",
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(attendee)
    return _serialize_attendee(db, attendee)


@router.get("/api/v1/attendees", response_model=AttendeeListResponse)
def list_attendee_profiles(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendeeListResponse:
    stmt = select(AttendeeProfile)
    if current_user.role != "admin":
        stmt = stmt.where(AttendeeProfile.user_id == current_user.id)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(AttendeeProfile.id.asc()).limit(limit).offset(offset)).all()
    return AttendeeListResponse(
        items=[_serialize_attendee(db, r) for r in rows],
        total=int(total),
    )


@router.get("/api/v1/attendees/{attendee_id}", response_model=AttendeeResponse)
def get_attendee_profile(
    attendee_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendeeResponse:
    attendee = _get_authorized_attendee(db, attendee_id, current_user)
    return _serialize_attendee(db, attendee)


@router.patch("/api/v1/attendees/{attendee_id}", response_model=AttendeeResponse)
def update_attendee_profile(
    attendee_id: int,
    payload: AttendeeUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendeeResponse:
    attendee = _get_authorized_attendee(db, attendee_id, current_user)
    try:
        if payload.full_name is not None:
            attendee.full_name = payload.full_name.strip()
        if payload.nationality_code is not None:
            attendee.nationality_code = payload.nationality_code.strip().upper()

        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="attendee_profile",
            entity_id=attendee.id,
            action="attendee_profile_updated",
            details={"nationality_code": attendee.nationality_code},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(attendee)
    return _serialize_attendee(db, attendee)


@router.post("/api/v1/attendees/{attendee_id}/verify", response_model=AttendeeResponse)
def simulate_attendee_verification(
    attendee_id: int,
    payload: SimulatedVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendeeResponse:
    attendee = _get_authorized_attendee(db, attendee_id, current_user)
    try:
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="identity_verification",
            entity_id=attendee.id,
            action="verification_requested",
            details={
                "requested_outcome": payload.simulated_outcome,
                "provider_mode": _verification_provider.PROVIDER_NAME,
            },
        )

        sim_result = _verification_provider.evaluate(
            attendee_profile_id=attendee.id,
            simulated_outcome=payload.simulated_outcome,
            expires_in_minutes=payload.expires_in_minutes,
        )
        ver = IdentityVerification(
            attendee_profile_id=attendee.id,
            provider_ref_token=sim_result.provider_ref_token,
            status=sim_result.status,
            verified_at=sim_result.verified_at,
            expires_at=sim_result.expires_at,
        )
        db.add(ver)
        db.flush()

        outcome_action = (
            "verification_succeeded" if sim_result.status == "verified" else "verification_not_verified"
        )
        record_audit_event(
            db,
            actor_user_id=current_user.id,
            entity_type="identity_verification",
            entity_id=ver.id,
            action=outcome_action,
            details={
                "attendee_profile_id": attendee.id,
                "status": sim_result.status,
                "provider_mode": _verification_provider.PROVIDER_NAME,
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(attendee)
    return _serialize_attendee(db, attendee)