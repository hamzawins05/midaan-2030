from __future__ import annotations

import hashlib
import hmac
import os
import re

from backend.db.config import DatabaseSettings


class IdentityConfigurationError(RuntimeError):
    """Raised when required identity pepper configuration is missing or unsafe."""


def get_identity_pepper(settings: DatabaseSettings | None = None) -> str:
    pepper = ""
    if settings is not None and settings.identity_pepper:
        pepper = settings.identity_pepper.strip()
    if not pepper:
        pepper = (os.getenv("MIDAAN_IDENTITY_PEPPER") or "").strip()
    if len(pepper) < 16:
        raise IdentityConfigurationError(
            "MIDAAN_IDENTITY_PEPPER must be configured with at least 16 characters."
        )
    return pepper


def normalize_identity_input(
    *,
    raw_identifier: str,
    nationality_code: str,
    document_type: str = "PASSPORT",
) -> str:
    cleaned_id = re.sub(r"\s+", " ", raw_identifier.strip().lower())
    cleaned_nat = nationality_code.strip().upper()
    cleaned_doc = re.sub(r"[^A-Z0-9_-]", "", document_type.strip().upper()) or "PASSPORT"
    if not cleaned_id or not cleaned_nat:
        raise ValueError("Identity identifier and nationality code are required.")
    return f"doc:{cleaned_doc}|nat:{cleaned_nat}|id:{cleaned_id}"


def compute_identity_fingerprint(
    *,
    raw_identifier: str,
    nationality_code: str,
    document_type: str = "PASSPORT",
    settings: DatabaseSettings | None = None,
) -> str:
    pepper = get_identity_pepper(settings)
    canonical = normalize_identity_input(
        raw_identifier=raw_identifier,
        nationality_code=nationality_code,
        document_type=document_type,
    )
    return hmac.new(
        pepper.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()