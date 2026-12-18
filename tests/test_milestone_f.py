from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import os
import pytest
from fastapi.testclient import TestClient
from uuid import uuid4
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session, sessionmaker

from backend.core.security import hash_password
from backend.db.base import Base, utc_now
from backend.db.models import (
    AttendeeProfile,
    AuditLog,
    IdentityMatchClaim,
    IdentityVerification,
    Match,
    Payment,
    Refund,
    Reservation,
    ReservationAttendee,
    Stadium,
    Team,
    Ticket,
    TicketCategory,
    TicketInventory,
    TicketTransfer,
    User,
)
from backend.main import app
from backend.services.admission_service import validate_and_admit_ticket
from backend.db.seed_demo import seed_demo_catalog
from backend.services.identity_service import compute_identity_fingerprint
from backend.services.payment_service import simulate_payment
from backend.services.reservation_service import ReservationAttendeeInput, create_reservation
from backend.services.return_service import (
    ReturnConflictError,
    ReturnEligibilityError,
    return_ticket_and_simulate_refund,
)
from backend.services.ticket_service import generate_qr_credential, get_qr_signing_secret


@pytest.fixture()
def f_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-32-chars-midaan-2030")
    monkeypatch.setenv("MIDAAN_QR_SECRET", "test-qr-secret-at-least-32-chars-midaan-2030")
    monkeypatch.setenv("MIDAAN_RETURN_POLICY_CODE", "SIMULATED_DEMO_RETURN_V1")
    monkeypatch.setenv("MIDAAN_RETURN_REFUND_RATE", "1.00")

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    from backend.api.deps import get_db

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with SessionLocal() as db:
        seed_demo_catalog(db)

    with TestClient(app) as client:
        yield client, SessionLocal

    app.dependency_overrides.clear()


def _register_and_login(client: TestClient, email: str, password: str = "FanPass123") -> dict[str, str]:
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": "Test Fan", "nationality_code": "MA"},
    )
    assert r.status_code in (200, 201)
    lr = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert lr.status_code == 200
    return {"Authorization": f"Bearer {lr.json()['access_token']}"}


def _create_verified_attendee(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str,
    doc_ref: str,
    nat: str = "MA",
) -> int:
    cr = client.post(
        "/api/v1/attendees",
        headers=headers,
        json={
            "full_name": name,
            "nationality_code": nat,
            "identity_document_ref": doc_ref,
            "document_type": "PASSPORT",
        },
    )
    assert cr.status_code == 201
    att_id = cr.json()["id"]
    vr = client.post(
        f"/api/v1/attendees/{att_id}/verify",
        headers=headers,
        json={"simulated_outcome": "verified", "expires_in_minutes": 1440},
    )
    assert vr.status_code == 200
    return att_id


def _create_multi_ticket_reservation(
    client: TestClient,
    SessionLocal: sessionmaker[Session],
    *,
    email: str,
    count: int = 3,
    doc_prefix: str = "DOC-MF",
) -> tuple[dict[str, str], int, int, list[int]]:
    headers = _register_and_login(client, email)
    matches = client.get("/api/v1/matches").json()["items"]
    match_id = matches[0]["id"]
    inv_data = client.get(f"/api/v1/matches/{match_id}/inventory").json()["categories"]
    cat_id = inv_data[0]["category_id"]

    items = []
    for idx in range(count):
        att_id = _create_verified_attendee(
            client,
            headers,
            name=f"Fan {doc_prefix} {idx}",
            doc_ref=f"{doc_prefix}-{idx}",
        )
        items.append({"attendee_profile_id": att_id, "category_id": cat_id})

    res_resp = client.post(
        "/api/v1/reservations",
        headers=headers,
        json={"match_id": match_id, "items": items, "idempotency_key": f"idem-res-{doc_prefix}"},
    )
    assert res_resp.status_code == 201
    res_id = res_resp.json()["id"]

    pay_resp = client.post(
        "/api/v1/payments/simulate",
        headers=headers,
        json={
            "reservation_id": res_id,
            "simulated_outcome": "succeeded",
            "idempotency_key": f"idem-pay-{doc_prefix}",
        },
    )
    assert pay_resp.status_code == 201

    with SessionLocal() as db:
        ra_ids = [
            ra.id
            for ra in db.scalars(
                select(ReservationAttendee)
                .where(ReservationAttendee.reservation_id == res_id)
                .order_by(ReservationAttendee.id.asc())
            ).all()
        ]
        tickets = db.scalars(
            select(Ticket)
            .where(Ticket.reservation_attendee_id.in_(ra_ids))
            .order_by(Ticket.id.asc())
        ).all()
        ticket_ids = [t.id for t in tickets]

    assert len(ticket_ids) == count
    return headers, match_id, res_id, ticket_ids


def test_single_and_multi_ticket_return_refund_qr_inventory_and_full_return_state(
    f_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, SessionLocal = f_client
    monkeypatch.setenv("MIDAAN_RETURN_REFUND_RATE", "0.50")

    headers, match_id, res_id, ticket_ids = _create_multi_ticket_reservation(
        client, SessionLocal, email="mf_fan1@example.com", count=3, doc_prefix="MF1"
    )
    t1_id, t2_id, t3_id = ticket_ids

    with SessionLocal() as db:
        t2 = db.scalar(select(Ticket).where(Ticket.id == t2_id))
        ra2 = db.scalar(select(ReservationAttendee).where(ReservationAttendee.id == t2.reservation_attendee_id))
        inv_before = db.scalar(
            select(TicketInventory).where(
                TicketInventory.match_id == match_id,
                TicketInventory.category_id == ra2.category_id,
            )
        ).available_count
        expected_refund = (Decimal(str(ra2.unit_price_usd)) * Decimal("0.50")).quantize(Decimal("0.01"))
        att2_id = t2.attendee_profile_id
        claim_before = db.scalar(
            select(IdentityMatchClaim).where(
                IdentityMatchClaim.attendee_profile_id == att2_id,
                IdentityMatchClaim.match_id == match_id,
                IdentityMatchClaim.reservation_id == res_id,
            )
        )
        assert claim_before is not None and claim_before.status == "active"

    # Return ticket 2 only
    ret2 = client.post(
        f"/api/v1/tickets/{t2_id}/return",
        headers=headers,
        json={"reason": "Plan change for attendee 2", "idempotency_key": "ret-key-t2"},
    )
    assert ret2.status_code == 201
    body2 = ret2.json()
    assert body2["ticket_id"] == t2_id
    assert body2["ticket_status"] == "returned"
    assert body2["qr_active"] is False
    assert body2["reservation_status"] == "partially_refunded"
    assert body2["payment_status"] == "partially_refunded"
    assert body2["is_simulated_refund"] is True
    assert body2["simulation_mode"] == "simulated_only"
    assert Decimal(str(body2["refund_amount_usd"])) == expected_refund

    # Tickets 1 and 3 stay active; inventory increased by exactly 1; claim released for att2
    t1_after = client.get(f"/api/v1/tickets/{t1_id}", headers=headers).json()
    t3_after = client.get(f"/api/v1/tickets/{t3_id}", headers=headers).json()
    assert t1_after["status"] == "active" and t1_after["qr_active"] is True
    assert t3_after["status"] == "active" and t3_after["qr_active"] is True

    with SessionLocal() as db:
        t2_db = db.scalar(select(Ticket).where(Ticket.id == t2_id))
        inv_after = db.scalar(
            select(TicketInventory).where(
                TicketInventory.match_id == match_id,
                TicketInventory.category_id == db.scalar(
                    select(ReservationAttendee.category_id).where(ReservationAttendee.id == t2_db.reservation_attendee_id)
                ),
            )
        ).available_count
        assert inv_after == inv_before + 1

        claim_after = db.scalar(
            select(IdentityMatchClaim).where(
                IdentityMatchClaim.attendee_profile_id == att2_id,
                IdentityMatchClaim.match_id == match_id,
                IdentityMatchClaim.reservation_id == res_id,
            )
        )
        assert claim_after is not None and claim_after.status == "released"

        # Verify attendee 2 can now claim the match again
        reclaim = client.post(
            f"/api/v1/attendees/{att2_id}/verify",
            headers=headers,
            json={"simulated_outcome": "verified", "expires_in_minutes": 1440},
        )
        assert reclaim.status_code == 200
        res2 = client.post(
            "/api/v1/reservations",
            headers=headers,
            json={
                "match_id": match_id,
                "items": [{"attendee_profile_id": att2_id, "category_id": db.scalar(select(ReservationAttendee.category_id).where(ReservationAttendee.id == t2_db.reservation_attendee_id))}],
                "idempotency_key": "reclaim-res-att2",
            },
        )
        assert res2.status_code == 201, f"res2 failed: {res2.status_code} {res2.text}"

    # Reject admission on returned ticket 2
    with SessionLocal() as db:
        scanner = User(
            email="mf_scanner@example.com",
            password_hash=hash_password("ScanPass123"),
            role="scanner",
            is_active=True,
        )
        db.add(scanner)
        db.commit()
        db.refresh(scanner)
        t2_row = db.scalar(select(Ticket).where(Ticket.id == t2_id))
        secret = get_qr_signing_secret()
        nonce, sig, cred = generate_qr_credential(secret)
        t2_row.qr_nonce = nonce
        t2_row.qr_signature = sig
        db.commit()
        adm = validate_and_admit_ticket(
            db,
            scanner_user=scanner,
            qr_credential=cred,
            match_id=match_id,
            gate_code="G-F1",
        )
        assert adm["admitted"] is False
        assert adm["outcome"] == "ticket_inactive"

    # GET return endpoints work and list accessible returns
    get_by_ticket = client.get(f"/api/v1/tickets/{t2_id}/return", headers=headers)
    assert get_by_ticket.status_code == 200
    list_ret = client.get("/api/v1/returns", headers=headers)
    assert list_ret.status_code == 200 and list_ret.json()["total"] == 1
    ret_id = get_by_ticket.json()["id"]
    get_by_id = client.get(f"/api/v1/returns/{ret_id}", headers=headers)
    assert get_by_id.status_code == 200

    # Return remaining tickets 1 and 3 -> reservation becomes refunded
    r1 = client.post(f"/api/v1/tickets/{t1_id}/return", headers=headers, json={"idempotency_key": "ret-t1"})
    assert r1.status_code == 201 and r1.json()["reservation_status"] == "partially_refunded"
    r3 = client.post(f"/api/v1/tickets/{t3_id}/return", headers=headers, json={"idempotency_key": "ret-t3"})
    assert r3.status_code == 201 and r3.json()["reservation_status"] == "refunded"
    assert r3.json()["payment_status"] == "refunded"


def test_security_eligibility_idempotency_and_rollback(f_client) -> None:
    client, SessionLocal = f_client
    headers, match_id, res_id, ticket_ids = _create_multi_ticket_reservation(
        client, SessionLocal, email="mf_owner@example.com", count=3, doc_prefix="MFSEC"
    )
    t1_id, t2_id, t3_id = ticket_ids

    # Unauthenticated rejected
    assert client.post(f"/api/v1/tickets/{t1_id}/return").status_code == 401
    assert client.get("/api/v1/returns").status_code == 401

    # Invalid ticket ID -> 404
    assert client.post("/api/v1/tickets/999999/return", headers=headers).status_code == 404

    # Another fan cannot return or read another user's return
    other_headers = _register_and_login(client, "mf_other@example.com")
    assert client.post(f"/api/v1/tickets/{t1_id}/return", headers=other_headers).status_code == 403

    # Client cannot supply refund_amount_usd
    bad_payload = client.post(
        f"/api/v1/tickets/{t1_id}/return",
        headers=headers,
        json={"refund_amount_usd": "999.00"},
    )
    assert bad_payload.status_code == 422

    # Idempotency replay vs conflicting reason on same key
    ok1 = client.post(
        f"/api/v1/tickets/{t1_id}/return",
        headers=headers,
        json={"reason": "Cannot attend", "idempotency_key": "same-key-01"},
    )
    assert ok1.status_code == 201
    replay = client.post(
        f"/api/v1/tickets/{t1_id}/return",
        headers=headers,
        json={"reason": "Cannot attend", "idempotency_key": "same-key-01"},
    )
    assert replay.status_code == 201 and replay.json()["id"] == ok1.json()["id"]

    conflict = client.post(
        f"/api/v1/tickets/{t1_id}/return",
        headers=headers,
        json={"reason": "Different reason", "idempotency_key": "same-key-01"},
    )
    assert conflict.status_code == 409

    # Another fan cannot access existing return record
    ret_id = ok1.json()["id"]
    assert client.get(f"/api/v1/returns/{ret_id}", headers=other_headers).status_code == 403

    # Already returned ticket cannot be returned again
    assert client.post(f"/api/v1/tickets/{t1_id}/return", headers=headers).status_code == 409

    # Admitted ticket cannot be returned
    with SessionLocal() as db:
        scanner = User(
            email="mf_sec_scanner@example.com",
            password_hash=hash_password("ScanPass123"),
            role="scanner",
            is_active=True,
        )
        db.add(scanner)
        db.commit()
        db.refresh(scanner)
        t2 = db.scalar(select(Ticket).where(Ticket.id == t2_id))
        secret = get_qr_signing_secret()
        nonce, sig, cred = generate_qr_credential(secret)
        t2.qr_nonce = nonce
        t2.qr_signature = sig
        db.commit()
        adm = validate_and_admit_ticket(
            db, scanner_user=scanner, qr_credential=cred, match_id=match_id, gate_code="G-SEC"
        )
        assert adm["admitted"] is True
    assert client.post(f"/api/v1/tickets/{t2_id}/return", headers=headers).status_code == 422

    # Transferred ticket cannot be returned
    with SessionLocal() as db:
        t1_row = db.scalar(select(Ticket).where(Ticket.id == t1_id))
        t3 = db.scalar(select(Ticket).where(Ticket.id == t3_id))
        t3.status = "transferred"
        t3.qr_active = False
        db.add(
            TicketTransfer(
                ticket_id=t3.id,
                from_attendee_id=t3.attendee_profile_id,
                to_attendee_id=t1_row.attendee_profile_id,
                previous_qr_nonce=t3.qr_nonce,
                new_qr_nonce=f"transferred_{t3.qr_nonce[:16]}",
                status="completed",
            )
        )
        db.commit()
    assert client.post(f"/api/v1/tickets/{t3_id}/return", headers=headers).status_code == 422

    # Verify audit actions recorded without leaking secrets
    with SessionLocal() as db:
        actions = {a.action for a in db.scalars(select(AuditLog)).all()}
        assert "ticket_return_requested" in actions
        assert "ticket_return_completed" in actions
        assert "refund_simulated" in actions
        assert "ticket_return_rejected" in actions
        for log in db.scalars(select(AuditLog)).all():
            assert "m2030." not in log.details_json
            assert "secret" not in log.details_json.lower()


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent return test",
)
def test_postgres_concurrent_returns_single_refund_and_inventory(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-32-chars-2030-midaan")
    monkeypatch.setenv("MIDAAN_QR_SECRET", "pg-test-qr-secret-at-least-32-chars-2030")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        seed_demo_catalog(db)
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        inv.total_allocatable = max(inv.total_allocatable, 10)
        inv.available_count = 5
        db.commit()

        email = "pg_mf_conc@example.com"
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            u = User(email=email, password_hash=hash_password("FanPass123"), role="fan", is_active=True)
            db.add(u)
            db.flush()

        fp = compute_identity_fingerprint(raw_identifier=f"PG-MF-CONC-{uuid4().hex[:10]}", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(user_id=u.id, full_name="PG MF Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            db.add(
                IdentityVerification(
                    attendee_profile_id=att.id,
                    provider_ref_token=f"simver_{uuid4().hex[:16]}",
                    status="verified",
                    verified_at=utc_now(),
                    expires_at=utc_now() + timedelta(hours=24),
                )
            )
        db.commit()

        res = create_reservation(
            db,
            current_user=u,
            match_id=m1.id,
            items=[ReservationAttendeeInput(attendee_profile_id=att.id, category_id=cat.id)],
            idempotency_key=f"pg-mf-res-{uuid4().hex[:12]}",
        )
        payment = simulate_payment(
            db,
            current_user=u,
            reservation_id=res.id,
            simulated_outcome="succeeded",
            idempotency_key=f"pg-mf-pay-{uuid4().hex[:12]}",
        )
        assert payment.status == "succeeded"
        inv_before = db.scalar(select(TicketInventory.available_count).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id))
        ticket = db.scalar(select(Ticket).where(Ticket.match_id == m1.id, Ticket.attendee_profile_id == att.id))
        assert ticket is not None
        user_id, ticket_id, att_id, match_id, res_id = u.id, ticket.id, att.id, m1.id, res.id

    def _worker() -> bool:
        with SessionLocal() as s:
            u_obj = s.scalar(select(User).where(User.id == user_id))
            try:
                return_ticket_and_simulate_refund(
                    s,
                    current_user=u_obj,
                    ticket_id=ticket_id,
                    reason="Concurrent test",
                )
                return True
            except (ReturnConflictError, ReturnEligibilityError):
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_worker)
        f2 = pool.submit(_worker)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count(True) == 1

    with SessionLocal() as db:
        refunds = db.scalars(select(Refund).where(Refund.ticket_id == ticket_id)).all()
        assert len(refunds) == 1
        inv_after = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == match_id, TicketInventory.category_id == cat.id)
        ).available_count
        assert inv_after == inv_before + 1
        claim = db.scalar(
            select(IdentityMatchClaim).where(
                IdentityMatchClaim.attendee_profile_id == att_id,
                IdentityMatchClaim.match_id == match_id,
                IdentityMatchClaim.reservation_id == res_id,
            )
        )
        assert claim is not None and claim.status == "released"
