from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import re
from typing import Any

import jwt
from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_DEFAULT_DEV_SECRET = "dev-only-change-midaan-jwt-secret-in-env"
_PASSWORD_POLICY = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,}$")


def get_jwt_secret() -> str:
    secret = os.getenv("MIDAAN_JWT_SECRET") or os.getenv("JWT_SECRET_KEY")
    if secret and len(secret.strip()) >= 16:
        return secret.strip()
    return _DEFAULT_DEV_SECRET


def get_jwt_algorithm() -> str:
    return os.getenv("MIDAAN_JWT_ALGORITHM", "HS256")


def get_access_token_expire_minutes() -> int:
    raw = os.getenv("MIDAAN_ACCESS_TOKEN_EXPIRE_MINUTES", "60")
    try:
        minutes = int(raw)
        return minutes if minutes > 0 else 60
    except ValueError:
        return 60


def validate_password_strength(password: str) -> None:
    if not _PASSWORD_POLICY.match(password):
        raise ValueError("Password must be at least 8 characters long and include at least one letter and one number.")


def hash_password(password: str) -> str:
    validate_password_strength(password)
    return _pwd_context.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        return _pwd_context.verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=get_access_token_expire_minutes())
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=get_jwt_algorithm())


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[get_jwt_algorithm()],
        options={"require": ["sub", "role", "exp", "iat"]},
    )