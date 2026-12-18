from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.core.security import (
    create_access_token,
    get_access_token_expire_minutes,
    hash_password,
    verify_password,
)
from backend.db.models import AttendeeProfile, User
from backend.db.seed_demo import compute_identity_hmac
from backend.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserProfileResponse,
)

router = APIRouter(tags=["Authentication & Profile"])


def _build_profile_response(db: Session, user: User) -> UserProfileResponse:
    profile = db.scalar(select(AttendeeProfile).where(AttendeeProfile.user_id == user.id))
    return UserProfileResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        display_name=profile.full_name if profile else None,
        nationality_code=profile.nationality_code if profile else None,
    )


@router.post("/api/v1/auth/register", response_model=UserProfileResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: RegisterRequest, db: Session = Depends(get_db)) -> UserProfileResponse:
    normalized_email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    try:
        user = User(
            email=normalized_email,
            password_hash=hash_password(payload.password),
            role="fan",
            is_active=True,
        )
        db.add(user)
        db.flush()

        if payload.full_name or payload.nationality_code:
            seed_id = f"user:{user.id}:{normalized_email}"
            attendee = AttendeeProfile(
                user_id=user.id,
                full_name=(payload.full_name or normalized_email.split("@")[0]).strip(),
                nationality_code=(payload.nationality_code or "MA").strip().upper(),
                identity_hmac_hash=compute_identity_hmac(seed_id),
            )
            db.add(attendee)
            db.flush()

        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(user)
    return _build_profile_response(db, user)


@router.post("/api/v1/auth/login", response_model=TokenResponse)
def login_user(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(user_id=user.id, role=user.role)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in_minutes=get_access_token_expire_minutes(),
    )


@router.get("/api/v1/auth/me", response_model=UserProfileResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    return _build_profile_response(db, current_user)


@router.patch("/api/v1/users/me/profile", response_model=UserProfileResponse)
def update_my_profile(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    user = db.scalar(select(User).where(User.id == current_user.id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    try:
        profile = db.scalar(select(AttendeeProfile).where(AttendeeProfile.user_id == user.id))
        if profile is None:
            profile = AttendeeProfile(
                user_id=user.id,
                full_name=(payload.display_name or user.email.split("@")[0]).strip(),
                nationality_code=(payload.nationality_code or "MA").strip().upper(),
                identity_hmac_hash=compute_identity_hmac(f"user:{user.id}:{user.email}"),
            )
            db.add(profile)
        else:
            if payload.display_name is not None:
                profile.full_name = payload.display_name.strip()
            if payload.nationality_code is not None:
                profile.nationality_code = payload.nationality_code.strip().upper()

        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(user)
    return _build_profile_response(db, user)