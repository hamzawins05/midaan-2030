from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.models import (
    AttendeeProfile,
    Match,
    Payment,
    Reservation,
    ReservationAttendee,
    Stadium,
    Ticket,
    TicketCategory,
    User,
)
from backend.services.audit_service import record_audit_event

STATUS_CONFIRMED = "confirmed"
PAYMENT_SUCCEEDED = "succeeded"
TICKET_ACTIVE = "active"
MIN_QR_SECRET_BYTES = 32


class TicketServiceError(Exception):
    """Base error for ticket issuance and access."""


class TicketConfigurationError(TicketServiceError):
    pass


class TicketEligibilityError(TicketServiceError):
    pass


class TicketNotFoundError(TicketServiceError):
    pass


class TicketForbiddenError(TicketServiceError):
    pass


def get_qr_signing_secret() -> bytes:
    secret = os.getenv("MIDAAN_QR_SECRET", "").strip()
    raw_bytes = secret.encode("utf-8")
    if len(raw_bytes) < MIN_QR_SECRET_BYTES:
        raise TicketConfigurationError(
            "MIDAAN_QR_SECRET must be configured with at least 32 bytes for QR token signing."
        )
    return raw_bytes


def get_qr_verification_secrets() -> list[bytes]:
    primary = get_qr_signing_secret()
    keys = [primary]
    legacy = os.getenv("MIDAAN_QR_LEGACY_SECRET", "").strip()
    if legacy:
        legacy_bytes = legacy.encode("utf-8")
        if len(legacy_bytes) >= 16 and legacy_bytes not in keys:
            keys.append(legacy_bytes)
    return keys


def compute_qr_hmac(secret_key: bytes, qr_nonce: str, payload_token: str) -> str:
    return hmac.new(
        secret_key,
        f"{qr_nonce}:{payload_token}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_qr_credential(credential: str, *, qr_nonce: str, stored_signature: str) -> bool:
    if not credential or not qr_nonce or not stored_signature:
        return False
    parts = credential.split(".")
    if len(parts) != 3 or parts[0] != "m2030" or parts[1] != qr_nonce:
        return False
    for key in get_qr_verification_secrets():
        expected = compute_qr_hmac(key, qr_nonce, credential)
        if hmac.compare_digest(expected, stored_signature):
            return True
    return False


def generate_qr_credential(secret_key: bytes) -> tuple[str, str, str]:
    """Return (qr_nonce, hmac_hex_digest_for_db, public_qr_payload_token)."""
    qr_nonce = secrets.token_hex(16)
    random_secret_part = secrets.token_urlsafe(32)
    payload_token = f"m2030.{qr_nonce}.{random_secret_part}"
    mac_digest = compute_qr_hmac(secret_key, qr_nonce, payload_token)
    return qr_nonce, mac_digest, payload_token


def build_qr_svg(payload_label: str) -> str:
    """Render a deterministic clean SVG matrix visual for the ticket QR reference."""
    digest = hashlib.sha256(payload_label.encode("utf-8")).digest()
    grid_size = 21
    cell_px = 10
    margin = 16
    total_px = grid_size * cell_px + margin * 2
    rects: list[str] = []

    for row in range(grid_size):
        for col in range(grid_size):
            in_tl = row < 7 and col < 7
            in_tr = row < 7 and col >= grid_size - 7
            in_bl = row >= grid_size - 7 and col < 7
            if in_tl or in_tr or in_bl:
                border = (
                    row in (0, 6)
                    or col in (0, 6)
                    or (row >= grid_size - 7 and row in (grid_size - 7, grid_size - 1))
                    or (col >= grid_size - 7 and col in (grid_size - 7, grid_size - 1))
                )
                center = (
                    (2 <= row <= 4 and 2 <= col <= 4)
                    or (2 <= row <= 4 and grid_size - 5 <= col <= grid_size - 3)
                    or (grid_size - 5 <= row <= grid_size - 3 and 2 <= col <= 4)
                )
                dark = border or center
            else:
                bit_idx = (row * grid_size + col) % (len(digest) * 8)
                byte_val = digest[bit_idx // 8]
                dark = bool((byte_val >> (bit_idx % 8)) & 1)

            if dark:
                x = margin + col * cell_px
                y = margin + row * cell_px
                rects.append(
                    f'<rect x="{x}" y="{y}" width="{cell_px}" height="{cell_px}" fill="#111827"/>'
                )

    body = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_px} {total_px}" '
        f'width="{total_px}" height="{total_px}" role="img" aria-label="MIDAAN 2030 Ticket QR">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>{body}</svg>'
    )


def issue_tickets_for_confirmed_reservation(
    db: Session,
    *,
    reservation: Reservation,
    actor_user_id: int | None,
) -> list[Ticket]:
    if reservation.status != STATUS_CONFIRMED:
        raise TicketEligibilityError("Tickets can only be issued for confirmed reservations.")

    succeeded_payment = db.scalar(
        select(Payment).where(
            Payment.reservation_id == reservation.id,
            Payment.status == PAYMENT_SUCCEEDED,
        )
    )
    if succeeded_payment is None:
        raise TicketEligibilityError("A succeeded simulated payment is required before ticket issuance.")

    secret_key = get_qr_signing_secret()
    res_attendees = db.scalars(
        select(ReservationAttendee)
        .where(ReservationAttendee.reservation_id == reservation.id)
        .order_by(ReservationAttendee.id.asc())
    ).all()
    if not res_attendees:
        raise TicketEligibilityError("Reservation has no assigned attendees.")

    issued_tickets: list[Ticket] = []
    for ra in res_attendees:
        existing = db.scalar(
            select(Ticket).where(Ticket.reservation_attendee_id == ra.id)
        )
        if existing is not None:
            issued_tickets.append(existing)
            continue

        qr_nonce, qr_signature, _ = generate_qr_credential(secret_key)
        ticket_code = f"M2030-TKT-{secrets.token_hex(8).upper()}"

        ticket = Ticket(
            ticket_code=ticket_code,
            reservation_attendee_id=ra.id,
            match_id=reservation.match_id,
            attendee_profile_id=ra.attendee_profile_id,
            status=TICKET_ACTIVE,
            qr_nonce=qr_nonce,
            qr_signature=qr_signature,
            qr_active=True,
        )
        db.add(ticket)
        try:
            db.flush()
        except IntegrityError as exc:
            raise TicketEligibilityError(
                "Duplicate ticket issuance prevented for reservation attendee."
            ) from exc

        ra.status = "issued"
        issued_tickets.append(ticket)

        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="ticket",
            entity_id=ticket.id,
            action="ticket_issued",
            details={
                "reservation_id": reservation.id,
                "reservation_attendee_id": ra.id,
                "status": TICKET_ACTIVE,
            },
        )
        record_audit_event(
            db,
            actor_user_id=actor_user_id,
            entity_type="ticket",
            entity_id=ticket.id,
            action="qr_credential_generated",
            details={
                "reservation_id": reservation.id,
                "qr_active": True,
            },
        )

    return issued_tickets


def can_user_access_ticket(db: Session, *, user: User, ticket: Ticket) -> bool:
    if user.role == "admin":
        return True
    ra = db.scalar(select(ReservationAttendee).where(ReservationAttendee.id == ticket.reservation_attendee_id))
    if ra is not None:
        res = db.scalar(select(Reservation).where(Reservation.id == ra.reservation_id))
        if res is not None and res.purchaser_user_id == user.id:
            return True
    att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.id == ticket.attendee_profile_id))
    if att is not None and att.user_id == user.id:
        return True
    return False


def list_accessible_tickets(db: Session, *, user: User) -> list[Ticket]:
    all_tickets = db.scalars(select(Ticket).order_by(Ticket.id.asc())).all()
    if user.role == "admin":
        return list(all_tickets)
    return [t for t in all_tickets if can_user_access_ticket(db, user=user, ticket=t)]


def get_authorized_ticket(db: Session, *, user: User, ticket_id: int) -> Ticket:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
    if ticket is None:
        raise TicketNotFoundError("Ticket not found.")
    if not can_user_access_ticket(db, user=user, ticket=ticket):
        raise TicketForbiddenError("You are not authorized to access this ticket.")
    return ticket


def serialize_ticket(db: Session, ticket: Ticket) -> dict:
    ra = db.scalar(select(ReservationAttendee).where(ReservationAttendee.id == ticket.reservation_attendee_id))
    reservation_id = ra.reservation_id if ra is not None else 0
    category_id = ra.category_id if ra is not None else 0

    cat = db.scalar(select(TicketCategory).where(TicketCategory.id == category_id)) if category_id else None
    match = db.scalar(select(Match).where(Match.id == ticket.match_id))
    stadium = db.scalar(select(Stadium).where(Stadium.id == match.stadium_id)) if match is not None else None
    attendee = db.scalar(select(AttendeeProfile).where(AttendeeProfile.id == ticket.attendee_profile_id))

    return {
        "id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "reservation_id": reservation_id,
        "reservation_attendee_id": ticket.reservation_attendee_id,
        "match_id": ticket.match_id,
        "match_code": match.match_code if match is not None else f"MATCH-{ticket.match_id}",
        "stadium_name": stadium.name if stadium is not None else None,
        "stadium_city": stadium.city if stadium is not None else None,
        "category_id": category_id,
        "category_code": cat.code if cat is not None else "Standard",
        "attendee_display_name": attendee.full_name if attendee is not None else "Attendee",
        "status": ticket.status,
        "qr_active": ticket.qr_active,
        "qr_reference": f"QR-{ticket.ticket_code}",
        "qr_image_endpoint": f"/api/v1/tickets/{ticket.id}/qr",
        "is_demo_data": True,
        "issued_at": ticket.created_at,
    }