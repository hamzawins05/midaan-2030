from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import os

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
    IdentityMatchClaim,
    IdentityVerification,
    Match,
    Payment,
    Reservation,
    ReservationAttendee,
    Ticket,
    TicketCategory,
    TicketInventory,
    User,
)
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app
from backend.services.identity_service import compute_identity_fingerprint
from backend.services.payment_service import simulate_payment


@pytest.fixture()
def e1_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-32-chars-2030-midaan")
    monkeypatch.setenv("MIDAAN_JWT_SECRET", "local-dev-jwt-secret-key-2030-midaan-32b")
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


def _create_verified_attendee(client: TestClient, headers: dict[str, str], name: str, doc_ref: str) -> int:
    att = client.post(
        "/api/v1/attendees",
        headers=headers,
        json={"full_name": name, "nationality_code": "MA", "identity_document_ref": doc_ref},
    ).json()
    res = client.post(
        f"/api/v1/attendees/{att['id']}/verify",
        headers=headers,
        json={"simulated_outcome": "verified", "expires_in_minutes": 120},
    )
    assert res.status_code == 200
    return att["id"]


def _create_pending_reservation(client: TestClient, headers: dict[str, str], SessionLocal, doc_ref: str) -> tuple[int, Decimal]:
    att_id = _create_verified_attendee(client, headers, "Fan E1", doc_ref)
    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        match_id, cat_id = m1.id, cat.id

    resp = client.post(
        "/api/v1/reservations",
        headers=headers,
        json={"match_id": match_id, "items": [{"attendee_profile_id": att_id, "category_id": cat_id}]},
    )
    assert resp.status_code == 201
    body = resp.json()
    return int(body["id"]), Decimal(str(body["total_amount_usd"]))


def test_simulated_payment_success_and_server_amount_and_idempotency(e1_client) -> None:
    client, SessionLocal = e1_client
    h_a = _register_login(client, "e1_owner@example.com")
    res_id, expected_amount = _create_pending_reservation(client, h_a, SessionLocal, "DOC-E1-001")

    headers_idem = {**h_a, "Idempotency-Key": "e1-idem-key-001"}
    r1 = client.post(
        "/api/v1/payments/simulate",
        headers=headers_idem,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert r1.status_code == 201
    b1 = r1.json()
    assert b1["simulation_mode"] == "simulated_only"
    assert b1["status"] == "succeeded"
    assert b1["reservation_status"] == "confirmed"
    assert Decimal(str(b1["amount_usd"])) == expected_amount

    # Same idempotency key + same payload returns same payment record without duplicate
    r2 = client.post(
        "/api/v1/payments/simulate",
        headers=headers_idem,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert r2.status_code == 201
    assert r2.json()["id"] == b1["id"]

    # Same idempotency key + different outcome/payload returns 409 conflict
    r_conflict = client.post(
        "/api/v1/payments/simulate",
        headers=headers_idem,
        json={"reservation_id": res_id, "simulated_outcome": "failed"},
    )
    assert r_conflict.status_code == 409

    # Second payment attempt on already confirmed reservation is rejected
    r_dup = client.post(
        "/api/v1/payments/simulate",
        headers=h_a,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded", "idempotency_key": "e1-idem-key-002"},
    )
    assert r_dup.status_code == 409

    with SessionLocal() as db:
        assert db.scalar(select(Ticket).where(Ticket.attendee_profile_id > 0)) is not None
        claims = db.scalars(select(IdentityMatchClaim).where(IdentityMatchClaim.reservation_id == res_id)).all()
        assert len(claims) == 1 and claims[0].status == "active"
        attendees = db.scalars(select(ReservationAttendee).where(ReservationAttendee.reservation_id == res_id)).all()
        assert len(attendees) == 1 and attendees[0].status == "issued"
        audit_actions = {a.action for a in db.scalars(select(AuditLog)).all()}
        assert "payment_initiated" in audit_actions
        assert "payment_succeeded" in audit_actions


def test_simulated_payment_failure_ownership_and_expired_or_cancelled_rejected(e1_client) -> None:
    client, SessionLocal = e1_client
    h_a = _register_login(client, "e1_fail_owner@example.com")
    h_b = _register_login(client, "e1_other_user@example.com")

    res_id, _ = _create_pending_reservation(client, h_a, SessionLocal, "DOC-E1-FAIL-1")

    # Non-owner forbidden
    forbidden = client.post(
        "/api/v1/payments/simulate",
        headers=h_b,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert forbidden.status_code == 403

    # Failed simulated payment leaves reservation pending_payment and creates no tickets
    failed_pay = client.post(
        "/api/v1/payments/simulate",
        headers=h_a,
        json={"reservation_id": res_id, "simulated_outcome": "failed"},
    )
    assert failed_pay.status_code == 201
    assert failed_pay.json()["status"] == "failed"
    assert failed_pay.json()["reservation_status"] == "pending_payment"

    with SessionLocal() as db:
        res_obj = db.scalar(select(Reservation).where(Reservation.id == res_id))
        assert res_obj.status == "pending_payment"
        assert db.scalar(select(Ticket)) is None

    # Expired reservation cannot be paid
    res_exp_id, _ = _create_pending_reservation(client, h_a, SessionLocal, "DOC-E1-EXP-1")
    with SessionLocal() as db:
        res_exp = db.scalar(select(Reservation).where(Reservation.id == res_exp_id))
        res_exp.expires_at = utc_now() - timedelta(minutes=10)
        db.commit()

    exp_pay = client.post(
        "/api/v1/payments/simulate",
        headers=h_a,
        json={"reservation_id": res_exp_id, "simulated_outcome": "succeeded"},
    )
    assert exp_pay.status_code == 409

    # Cancelled reservation cannot be paid
    res_can_id, _ = _create_pending_reservation(client, h_a, SessionLocal, "DOC-E1-CAN-1")
    cancel_resp = client.post(f"/api/v1/reservations/{res_can_id}/cancel", headers=h_a)
    assert cancel_resp.status_code == 200
    can_pay = client.post(
        "/api/v1/payments/simulate",
        headers=h_a,
        json={"reservation_id": res_can_id, "simulated_outcome": "succeeded"},
    )
    assert can_pay.status_code == 409


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent payment tests",
)
def test_postgres_concurrent_simulated_payment_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-32-chars-2030-midaan")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        seed_demo_catalog(db)
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        inv.available_count = 10
        db.commit()

        email = "pg_e1_conc@example.com"
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            u = User(email=email, password_hash="hashed_test_pw", role="fan", is_active=True)
            db.add(u)
            db.flush()

        fp = compute_identity_fingerprint(raw_identifier="PG-E1-CONC-01", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(user_id=u.id, full_name="E1 Conc Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            db.add(
                IdentityVerification(
                    attendee_profile_id=att.id,
                    provider_ref_token="simver_pg_e1_conc_01",
                    status="verified",
                    verified_at=utc_now(),
                    expires_at=utc_now() + timedelta(hours=24),
                )
            )
        db.commit()

        res = Reservation(
            purchaser_user_id=u.id,
            match_id=m1.id,
            status="pending_payment",
            total_amount_usd=Decimal(str(cat.demo_price_usd)),
            expires_at=utc_now() + timedelta(minutes=15),
            inventory_restored=False,
        )
        db.add(res)
        db.flush()
        db.add(
            ReservationAttendee(
                reservation_id=res.id,
                category_id=cat.id,
                attendee_profile_id=att.id,
                unit_price_usd=Decimal(str(cat.demo_price_usd)),
                status="reserved",
            )
        )
        db.add(
            IdentityMatchClaim(
                attendee_profile_id=att.id,
                match_id=m1.id,
                reservation_id=res.id,
                status="active",
                released_at=None,
            )
        )
        db.commit()
        user_id, res_id = u.id, res.id

    def _attempt_pay(idx: int) -> bool:
        with SessionLocal() as s:
            u_obj = s.scalar(select(User).where(User.id == user_id))
            try:
                simulate_payment(
                    s,
                    current_user=u_obj,
                    reservation_id=res_id,
                    simulated_outcome="succeeded",
                    idempotency_key=f"pg-e1-race-{idx}",
                )
                return True
            except Exception:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_pay, 1)
        f2 = pool.submit(_attempt_pay, 2)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count(True) == 1

    with SessionLocal() as db:
        res_final = db.scalar(select(Reservation).where(Reservation.id == res_id))
        assert res_final.status == "confirmed"
        succeeded_payments = db.scalars(
            select(Payment).where(Payment.reservation_id == res_id, Payment.status == "succeeded")
        ).all()
        assert len(succeeded_payments) == 1