from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.db.models import AuditLog

_FORBIDDEN_KEYS = frozenset({
    "raw_id",
    "passport_number",
    "national_id",
    "identity_value",
    "identity_hmac_hash",
    "fingerprint",
    "password",
    "password_hash",
    "document_scan",
})


def _sanitize_details(details: dict[str, Any] | None) -> str:
    if not details:
        return "{}"
    cleaned: dict[str, Any] = {}
    for k, v in details.items():
        if k.lower() in _FORBIDDEN_KEYS:
            continue
        cleaned[k] = v
    return json.dumps(cleaned, sort_keys=True, default=str)


def record_audit_event(
    db: Session,
    *,
    actor_user_id: int | None,
    entity_type: str,
    entity_id: str | int,
    action: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        details_json=_sanitize_details(details),
    )
    db.add(entry)
    return entry