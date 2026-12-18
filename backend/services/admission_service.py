from __future__ import annotations

from datetime import datetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.base import utc_now
from backend.db.models import QRValidation, Ticket, User
from backend.services.audit_service import record_audit_event
from backend.services.ticket_service import TicketConfigurationError, verify_qr_credential


class AdmissionError(Exception):
    """Base error for admission validation."""


class AdmissionForbiddenError(AdmissionError):
    pass


class AdmissionPersistenceError(AdmissionError):
    pass


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bool(bind is not None and bind.dialect.name == "postgresql")


def _lock_ticket_by_nonce(db: Session, qr_nonce: str) -> Ticket | None:
    stmt = select(Ticket).where(Ticket.qr_nonce == qr_nonce)
    if _is_postgres(db):
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def _record_security_audit(
    db: Session,
    *,
    actor_user_id: int,
    action: str,
    entity_type: str,
    entity_id: int | str,
    match_id: int,
    gate_code: str,
    outcome: str,
) -> None:
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        details={
            "security_event": True,
            "match_id": match_id,
            "gate_code": gate_code,
            "outcome": outcome,
        },
    )


def validate_and_admit_ticket(
    db: Session,
    *,
    scanner_user: User,
    qr_credential: str,
    match_id: int,
    gate_code: str,
) -> dict:
    clean_gate = gate_code.strip() or "GATE-DEMO-01"
    validated_at = utc_now()

    if scanner_user.role not in ("scanner", "admin"):
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_unauthorized_scanner",
            entity_type="admission_attempt",
            entity_id=f"match:{match_id}",
            match_id=match_id,
            gate_code=clean_gate,
            outcome="unauthorized_scanner",
        )
        db.commit()
        raise AdmissionForbiddenError("Only authorized scanner or admin accounts can validate tickets.")

    parts = qr_credential.strip().split(".")
    if len(parts) != 3 or parts[0] != "m2030" or not parts[1]:
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_invalid_credential",
            entity_type="admission_attempt",
            entity_id=f"match:{match_id}",
            match_id=match_id,
            gate_code=clean_gate,
            outcome="invalid_credential",
        )
        db.commit()
        return {
            "outcome": "invalid_credential",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": None,
            "ticket_status": None,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    qr_nonce = parts[1]
    ticket = _lock_ticket_by_nonce(db, qr_nonce)
    if ticket is None:
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_invalid_credential",
            entity_type="admission_attempt",
            entity_id=f"match:{match_id}",
            match_id=match_id,
            gate_code=clean_gate,
            outcome="invalid_credential",
        )
        db.commit()
        return {
            "outcome": "invalid_credential",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": None,
            "ticket_status": None,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    try:
        is_authentic = verify_qr_credential(
            qr_credential.strip(),
            qr_nonce=ticket.qr_nonce,
            stored_signature=ticket.qr_signature,
        )
    except TicketConfigurationError:
        db.rollback()
        raise

    if not is_authentic:
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_invalid_credential",
            entity_type="ticket",
            entity_id=ticket.id,
            match_id=match_id,
            gate_code=clean_gate,
            outcome="invalid_credential",
        )
        db.commit()
        return {
            "outcome": "invalid_credential",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": None,
            "ticket_status": None,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    if ticket.match_id != match_id:
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_wrong_match",
            entity_type="ticket",
            entity_id=ticket.id,
            match_id=match_id,
            gate_code=clean_gate,
            outcome="wrong_match",
        )
        db.commit()
        return {
            "outcome": "wrong_match",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": ticket.ticket_code,
            "ticket_status": ticket.status,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    prior_admission = db.scalar(
        select(QRValidation.id).where(
            QRValidation.ticket_id == ticket.id,
            QRValidation.outcome == "admitted",
        )
    )
    if ticket.status == "used" or prior_admission is not None:
        try:
            with db.begin_nested():
                db.add(
                    QRValidation(
                        ticket_id=ticket.id,
                        gate_code=clean_gate,
                        outcome="duplicate_entry",
                        scanned_at=validated_at,
                    )
                )
        except IntegrityError:
            pass
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_duplicate_scan",
            entity_type="ticket",
            entity_id=ticket.id,
            match_id=match_id,
            gate_code=clean_gate,
            outcome="already_used",
        )
        db.commit()
        return {
            "outcome": "already_used",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": ticket.ticket_code,
            "ticket_status": ticket.status,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    if ticket.status != "active" or not ticket.qr_active:
        db.add(
            QRValidation(
                ticket_id=ticket.id,
                gate_code=clean_gate,
                outcome="invalid_or_inactive_qr",
                scanned_at=validated_at,
            )
        )
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_ticket_inactive",
            entity_type="ticket",
            entity_id=ticket.id,
            match_id=match_id,
            gate_code=clean_gate,
            outcome="ticket_inactive",
        )
        db.commit()
        return {
            "outcome": "ticket_inactive",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": ticket.ticket_code,
            "ticket_status": ticket.status,
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }

    try:
        ticket.status = "used"
        ticket.qr_active = False
        db.add(
            QRValidation(
                ticket_id=ticket.id,
                gate_code=clean_gate,
                outcome="admitted",
                scanned_at=validated_at,
            )
        )
        _record_security_audit(
            db,
            actor_user_id=scanner_user.id,
            action="admission_granted",
            entity_type="ticket",
            entity_id=ticket.id,
            match_id=match_id,
            gate_code=clean_gate,
            outcome="admitted",
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        return {
            "outcome": "already_used",
            "admitted": False,
            "match_id": match_id,
            "gate_code": clean_gate,
            "ticket_code": ticket.ticket_code,
            "ticket_status": "used",
            "simulation_mode": "demo_academic",
            "validated_at": validated_at,
        }
    except Exception as exc:
        db.rollback()
        raise AdmissionPersistenceError("Failed to persist ticket admission.") from exc

    db.refresh(ticket)
    return {
        "outcome": "admitted",
        "admitted": True,
        "match_id": match_id,
        "gate_code": clean_gate,
        "ticket_code": ticket.ticket_code,
        "ticket_status": ticket.status,
        "simulation_mode": "demo_academic",
        "validated_at": validated_at,
    }