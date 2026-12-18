from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import os
import secrets

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db
from backend.db.base import Base, utc_now
from backend.db.models import (
    AttendeeProfile,
    AuditLog,
    IdentityVerification,
    Match,
    QRValidation,
    Reservation,
    ReservationAttendee,
    Ticket,
    TicketCategory,
    TicketInventory,
    User,
)
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app
from backend.services.admission_service import (
    AdmissionPersistenceError,
    validate_and_admit_ticket,
)
from backend.services.identity_service import compute_identity_fingerprint
from backend.services.ticket_service import compute_qr_hmac, get_qr_signing_secret


@pytest.fixture()
def e3_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-32-chars-2030-midaan")
    monkeypatch.setenv("MIDAAN_JWT_SECRET", "local-dev-jwt-secret-key-2030-midaan-32b")
    monkeypatch.setenv("MIDAAN_QR_SECRET", "local-dev-qr-secret-key-2030-midaan-32b")
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        seed_demo_catalog(db)

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, SessionLocal
    app.dependency_overrides.clear()


def _register_login(client: TestClient, email: str, password: str = "FanPass123") -> dict[str, str]:
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _issue_test_credential_for_ticket(SessionLocal, ticket_id: int) -> str:
    secret = get_qr_signing_secret()
    nonce = secrets.token_hex(16)
    cred = f"m2030.{nonce}.{secrets.token_urlsafe(24)}"
    sig = compute_qr_hmac(secret, nonce, cred)
    with SessionLocal() as db:
        t = db.scalar(select(Ticket).where(Ticket.id == ticket_id))
        t.qr_nonce = nonce
        t.qr_signature = sig
        t.status = "active"
        t.qr_active = True
        db.commit()
    return cred


def _setup_confirmed_ticket(client: TestClient, SessionLocal, fan_email: str, doc_ref: str) -> tuple[int, int, str]:
    h_fan = _register_login(client, fan_email)
    att = client.post(
        "/api/v1/attendees",
        headers=h_fan,
        json={"full_name": "Attendee PII Check", "nationality_code": "MA", "identity_document_ref": doc_ref},
    ).json()
    client.post(
        f"/api/v1/attendees/{att['id']}/verify",
        headers=h_fan,
        json={"simulated_outcome": "verified", "expires_in_minutes": 120},
    )
    with SessionLocal() as db:
        matches = db.scalars(select(Match).order_by(Match.id.asc())).all()
        m1, m2 = matches[0], matches[1]
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        m1_id, m2_id, cat_id = m1.id, m2.id, cat.id

    res_id = client.post(
        "/api/v1/reservations",
        headers=h_fan,
        json={"match_id": m1_id, "items": [{"attendee_profile_id": att["id"], "category_id": cat_id}]},
    ).json()["id"]

    pay_resp = client.post(
        "/api/v1/payments/simulate",
        headers=h_fan,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert pay_resp.status_code == 201

    tickets = client.get("/api/v1/tickets", headers=h_fan).json()["items"]
    t_id = tickets[0]["id"]
    cred = _issue_test_credential_for_ticket(SessionLocal, t_id)
    return t_id, m1_id, m2_id, cred


def test_scanner_auth_validation_outcomes_and_no_pii_or_secret_logging(e3_client) -> None:
    client, SessionLocal = e3_client
    t_id, m1_id, m2_id, cred = _setup_confirmed_ticket(client, SessionLocal, "e3_fan@example.com", "DOC-E3-001")

    # Fan cannot scan as scanner
    h_fan = {"Authorization": f"Bearer {client.post('/api/v1/auth/login', json={'email': 'e3_fan@example.com', 'password': 'FanPass123'}).json()['access_token']}"}
    fan_scan = client.post(
        "/api/v1/admissions/validate",
        headers=h_fan,
        json={"qr_credential": cred, "match_id": m1_id, "gate_code": "G1"},
    )
    assert fan_scan.status_code == 403

    # Create scanner user in DB and log in
    with SessionLocal() as db:
        from backend.core.security import hash_password

        scanner = User(email="scanner_e3@example.com", password_hash=hash_password("ScanPass123"), role="scanner", is_active=True)
        db.add(scanner)
        db.commit()
    h_scanner = _register_login(client, "scanner_e3@example.com", "ScanPass123")

    # Wrong match rejected
    wrong_match = client.post(
        "/api/v1/admissions/validate",
        headers=h_scanner,
        json={"qr_credential": cred, "match_id": m2_id, "gate_code": "G1"},
    )
    assert wrong_match.status_code == 200
    assert wrong_match.json()["outcome"] == "wrong_match"
    assert wrong_match.json()["admitted"] is False

    # Tampered credential rejected
    tampered = cred[:-1] + ("A" if cred[-1] != "A" else "B")
    bad_cred = client.post(
        "/api/v1/admissions/validate",
        headers=h_scanner,
        json={"qr_credential": tampered, "match_id": m1_id, "gate_code": "G1"},
    )
    assert bad_cred.status_code == 200
    assert bad_cred.json()["outcome"] == "invalid_credential"

    # Valid admission
    ok_scan = client.post(
        "/api/v1/admissions/validate",
        headers=h_scanner,
        json={"qr_credential": cred, "match_id": m1_id, "gate_code": "G1"},
    )
    assert ok_scan.status_code == 200
    ok_body = ok_scan.json()
    assert ok_body["outcome"] == "admitted"
    assert ok_body["admitted"] is True
    assert "Attendee PII Check" not in str(ok_body)
    assert "DOC-E3-001" not in str(ok_body)

    # Duplicate scan rejected as already_used
    dup_scan = client.post(
        "/api/v1/admissions/validate",
        headers=h_scanner,
        json={"qr_credential": cred, "match_id": m1_id, "gate_code": "G1"},
    )
    assert dup_scan.status_code == 200
    assert dup_scan.json()["outcome"] == "already_used"
    assert dup_scan.json()["admitted"] is False

    # Verify raw credential never appears in audit logs
    with SessionLocal() as db:
        logs = db.scalars(select(AuditLog)).all()
        for entry in logs:
            assert cred not in (entry.details_json or "")


def test_inactive_ticket_and_persistence_failure_rollback(e3_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, SessionLocal = e3_client
    t_id, m1_id, _, cred = _setup_confirmed_ticket(client, SessionLocal, "e3_void@example.com", "DOC-E3-VOID")

    with SessionLocal() as db:
        from backend.core.security import hash_password

        scanner = User(email="scanner_e3_2@example.com", password_hash=hash_password("ScanPass123"), role="scanner", is_active=True)
        db.add(scanner)
        t = db.scalar(select(Ticket).where(Ticket.id == t_id))
        t.status = "voided"
        t.qr_active = False
        db.commit()

    h_scanner = _register_login(client, "scanner_e3_2@example.com", "ScanPass123")
    inactive_resp = client.post(
        "/api/v1/admissions/validate",
        headers=h_scanner,
        json={"qr_credential": cred, "match_id": m1_id, "gate_code": "G2"},
    )
    assert inactive_resp.status_code == 200
    assert inactive_resp.json()["outcome"] == "ticket_inactive"

    # Simulate persistence error on QRValidation commit -> ticket stays active and no admission persisted
    t2_id, m1_id2, _, cred2 = _setup_confirmed_ticket(client, SessionLocal, "e3_rb@example.com", "DOC-E3-RB")
    with SessionLocal() as db:
        scanner_user = db.scalar(select(User).where(User.email == "scanner_e3_2@example.com"))
        orig_commit = db.commit

        def _boom():
            raise RuntimeError("simulated db failure")

        monkeypatch.setattr(db, "commit", _boom)
        with pytest.raises(AdmissionPersistenceError):
            validate_and_admit_ticket(
                db,
                scanner_user=scanner_user,
                qr_credential=cred2,
                match_id=m1_id2,
                gate_code="G3",
            )
        monkeypatch.setattr(db, "commit", orig_commit)
        db.rollback()
        t2_after = db.scalar(select(Ticket).where(Ticket.id == t2_id))
        assert t2_after.status == "active"
        assert db.scalar(select(QRValidation).where(QRValidation.ticket_id == t2_id, QRValidation.outcome == "admitted")) is None


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent admission tests",
)
def test_postgres_concurrent_scans_admit_at_most_once(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-32-chars-2030-midaan")
    monkeypatch.setenv("MIDAAN_QR_SECRET", "pg-test-qr-secret-at-least-32-chars-2030")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    secret = get_qr_signing_secret()
    nonce = secrets.token_hex(16)
    cred = f"m2030.{nonce}.{secrets.token_urlsafe(24)}"
    sig = compute_qr_hmac(secret, nonce, cred)

    with SessionLocal() as db:
        seed_demo_catalog(db)
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        inv.available_count = 10

        scanner = db.scalar(select(User).where(User.email == "pg_e3_scanner@example.com"))
        if scanner is None:
            scanner = User(email="pg_e3_scanner@example.com", password_hash="hashed_pw", role="scanner", is_active=True)
            db.add(scanner)
            db.flush()

        fp = compute_identity_fingerprint(raw_identifier="PG-E3-SCAN-01", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(user_id=scanner.id, full_name="E3 PG Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            db.add(
                IdentityVerification(
                    attendee_profile_id=att.id,
                    provider_ref_token="simver_pg_e3_scan_01",
                    status="verified",
                    verified_at=utc_now(),
                    expires_at=utc_now() + timedelta(hours=24),
                )
            )
        db.flush()

        res = Reservation(
            purchaser_user_id=scanner.id,
            match_id=m1.id,
            status="confirmed",
            total_amount_usd=Decimal(str(cat.demo_price_usd)),
            expires_at=utc_now() + timedelta(minutes=15),
            inventory_restored=False,
        )
        db.add(res)
        db.flush()

        ra = ReservationAttendee(
            reservation_id=res.id,
            category_id=cat.id,
            attendee_profile_id=att.id,
            unit_price_usd=Decimal(str(cat.demo_price_usd)),
            status="issued",
        )
        db.add(ra)
        db.flush()

        ticket = Ticket(
            ticket_code=f"M2030-TKT-{secrets.token_hex(6).upper()}",
            reservation_attendee_id=ra.id,
            match_id=m1.id,
            attendee_profile_id=att.id,
            status="active",
            qr_nonce=nonce,
            qr_signature=sig,
            qr_active=True,
        )
        db.add(ticket)
        db.commit()
        scanner_id, match_id, ticket_id = scanner.id, m1.id, ticket.id

    def _scan_once() -> str:
        with SessionLocal() as s:
            u_obj = s.scalar(select(User).where(User.id == scanner_id))
            out = validate_and_admit_ticket(
                s,
                scanner_user=u_obj,
                qr_credential=cred,
                match_id=match_id,
                gate_code="GATE-PG-01",
            )
            return out["outcome"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_scan_once)
        f2 = pool.submit(_scan_once)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count("admitted") == 1
    assert outcomes.count("already_used") == 1

    with SessionLocal() as db:
        admitted_rows = db.scalars(
            select(QRValidation).where(QRValidation.ticket_id == ticket_id, QRValidation.outcome == "admitted")
        ).all()
        assert len(admitted_rows) == 1