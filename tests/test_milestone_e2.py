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
    IdentityVerification,
    Match,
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
from backend.services.ticket_service import TicketConfigurationError, issue_tickets_for_confirmed_reservation


@pytest.fixture()
def e2_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-32-chars-2030-midaan")
    monkeypatch.setenv("MIDAAN_JWT_SECRET", "local-dev-jwt-secret-key-2030-midaan-32b")
    monkeypatch.setenv("MIDAAN_QR_SECRET", "test-qr-secret-key-2030-midaan-32bytes")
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


def test_ticket_issuance_after_payment_multi_attendee_qr_and_ownership(e2_client) -> None:
    client, SessionLocal = e2_client
    h_purchaser = _register_login(client, "e2_purchaser@example.com")
    h_other = _register_login(client, "e2_other@example.com")

    att1 = _create_verified_attendee(client, h_purchaser, "Attendee One", "DOC-E2-ONE")
    att2 = _create_verified_attendee(client, h_purchaser, "Attendee Two", "DOC-E2-TWO")

    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cats = db.scalars(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc())).all()
        std_cat, prem_cat = cats[0], cats[1]
        match_id = m1.id

    res_resp = client.post(
        "/api/v1/reservations",
        headers=h_purchaser,
        json={
            "match_id": match_id,
            "items": [
                {"attendee_profile_id": att1, "category_id": std_cat.id},
                {"attendee_profile_id": att2, "category_id": prem_cat.id},
            ],
        },
    )
    assert res_resp.status_code == 201
    res_id = res_resp.json()["id"]

    # Failed payment cannot issue tickets
    fail_pay = client.post(
        "/api/v1/payments/simulate",
        headers=h_purchaser,
        json={"reservation_id": res_id, "simulated_outcome": "failed"},
    )
    assert fail_pay.status_code == 201
    assert client.get("/api/v1/tickets", headers=h_purchaser).json()["total"] == 0

    # Successful payment issues 1 ticket per attendee (2 total) and replays idempotently
    idem_headers = {**h_purchaser, "Idempotency-Key": "e2-pay-key-001"}
    pay_resp = client.post(
        "/api/v1/payments/simulate",
        headers=idem_headers,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert pay_resp.status_code == 201

    replay_resp = client.post(
        "/api/v1/payments/simulate",
        headers=idem_headers,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert replay_resp.status_code == 201

    tickets_resp = client.get("/api/v1/tickets", headers=h_purchaser)
    assert tickets_resp.status_code == 200
    t_list = tickets_resp.json()
    assert t_list["total"] == 2
    assert len({t["ticket_code"] for t in t_list["items"]}) == 2

    t0 = t_list["items"][0]
    assert t0["status"] == "active"
    assert t0["qr_active"] is True
    assert "qr_signature" not in t0
    assert "qr_nonce" not in t0
    assert "identity_hmac_hash" not in t0

    # Detail and QR SVG endpoints
    detail_resp = client.get(f"/api/v1/tickets/{t0['id']}", headers=h_purchaser)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["ticket_code"] == t0["ticket_code"]

    qr_resp = client.get(f"/api/v1/tickets/{t0['id']}/qr", headers=h_purchaser)
    assert qr_resp.status_code == 200
    assert "image/svg+xml" in qr_resp.headers["content-type"]
    assert "<svg" in qr_resp.text

    # Ownership isolation
    assert client.get(f"/api/v1/tickets/{t0['id']}", headers=h_other).status_code == 403
    assert client.get(f"/api/v1/tickets/{t0['id']}/qr", headers=h_other).status_code == 403

    with SessionLocal() as db:
        db_tickets = db.scalars(select(Ticket).order_by(Ticket.id.asc())).all()
        assert len(db_tickets) == 2
        for t in db_tickets:
            assert len(t.qr_signature) == 64
        actions = {a.action for a in db.scalars(select(AuditLog)).all()}
        assert "ticket_issued" in actions
        assert "qr_credential_generated" in actions


def test_missing_qr_secret_fails_safely_and_rolls_back(e2_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, SessionLocal = e2_client
    h_p = _register_login(client, "e2_missing_secret@example.com")
    att1 = _create_verified_attendee(client, h_p, "Secret Check Fan", "DOC-E2-SEC")

    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        match_id, cat_id = m1.id, cat.id

    res_id = client.post(
        "/api/v1/reservations",
        headers=h_p,
        json={"match_id": match_id, "items": [{"attendee_profile_id": att1, "category_id": cat_id}]},
    ).json()["id"]

    monkeypatch.setenv("MIDAAN_QR_SECRET", "short")
    pay_fail = client.post(
        "/api/v1/payments/simulate",
        headers=h_p,
        json={"reservation_id": res_id, "simulated_outcome": "succeeded"},
    )
    assert pay_fail.status_code == 409

    with SessionLocal() as db:
        res_obj = db.scalar(select(Reservation).where(Reservation.id == res_id))
        assert res_obj.status == "pending_payment"
        assert db.scalar(select(Ticket)) is None


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent ticket issuance tests",
)
def test_postgres_concurrent_ticket_issuance_idempotency(monkeypatch: pytest.MonkeyPatch) -> None:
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
        inv.available_count = 10
        db.commit()

        email = "pg_e2_conc@example.com"
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            u = User(email=email, password_hash="hashed_test_pw", role="fan", is_active=True)
            db.add(u)
            db.flush()

        fp = compute_identity_fingerprint(raw_identifier="PG-E2-CONC-01", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(user_id=u.id, full_name="E2 Conc Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            db.add(
                IdentityVerification(
                    attendee_profile_id=att.id,
                    provider_ref_token="simver_pg_e2_conc_01",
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
        ra = ReservationAttendee(
            reservation_id=res.id,
            category_id=cat.id,
            attendee_profile_id=att.id,
            unit_price_usd=Decimal(str(cat.demo_price_usd)),
            status="reserved",
        )
        db.add(ra)
        db.commit()
        user_id, res_id, ra_id = u.id, res.id, ra.id

    def _run_issue(worker_idx: int) -> bool:
        os.environ["MIDAAN_QR_SECRET"] = "pg-test-qr-secret-at-least-32-chars-2030"
        with SessionLocal() as s:
            u_obj = s.scalar(select(User).where(User.id == user_id))
            try:
                simulate_payment(
                    s,
                    current_user=u_obj,
                    reservation_id=res_id,
                    simulated_outcome="succeeded",
                    idempotency_key="pg-e2-shared-key",
                )
                return True
            except Exception:
                s.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run_issue, 0)
        f2 = pool.submit(_run_issue, 1)
        _ = [f1.result(), f2.result()]

    with SessionLocal() as db:
        tickets_for_ra = db.scalars(
            select(Ticket).where(Ticket.reservation_attendee_id == ra_id)
        ).all()
        assert len(tickets_for_ra) == 1