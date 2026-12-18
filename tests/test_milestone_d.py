from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import os

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db
from backend.db.base import Base, utc_now
from backend.db.models import (
    IdentityMatchClaim,
    Match,
    Reservation,
    TicketCategory,
    TicketInventory,
)
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app
from backend.schemas.reservation import ReservationAttendeeInput
from backend.services.reservation_service import create_reservation, expire_overdue_reservations


@pytest.fixture()
def d_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-16-chars-2030")
    monkeypatch.setenv("MIDAAN_RESERVATION_TTL_MINUTES", "15")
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


def test_reservation_creation_multi_attendee_ownership_and_idempotency(d_client) -> None:
    client, SessionLocal = d_client
    h_a = _register_login(client, "purchaser_a@example.com")
    h_b = _register_login(client, "purchaser_b@example.com")

    att_a1 = _create_verified_attendee(client, h_a, "Purchaser A", "DOC-A1-001")
    att_a2 = _create_verified_attendee(client, h_a, "Guest A2", "DOC-A2-002")
    att_b1 = _create_verified_attendee(client, h_b, "Purchaser B", "DOC-B1-003")

    # Unverified attendee rejected
    att_unverified = client.post(
        "/api/v1/attendees",
        headers=h_a,
        json={"full_name": "Unverified Guest", "nationality_code": "MA", "identity_document_ref": "DOC-UNV-004"},
    ).json()

    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cats = db.scalars(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc())).all()
        std_cat, vip_cat = cats[0], cats[2]
        inv_before = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == std_cat.id)
        )
        initial_std = inv_before.available_count

    # Reject unverified attendee
    bad_unv = client.post(
        "/api/v1/reservations",
        headers=h_a,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_unverified["id"], "category_id": std_cat.id}]},
    )
    assert bad_unv.status_code == 422

    # Reject attendee owned by another user
    bad_owner = client.post(
        "/api/v1/reservations",
        headers=h_a,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_b1, "category_id": std_cat.id}]},
    )
    assert bad_owner.status_code == 403

    # Multi-attendee reservation with idempotency key
    idem_headers = {**h_a, "Idempotency-Key": "idem-key-res-0001"}
    payload = {
        "match_id": m1.id,
        "items": [
            {"attendee_profile_id": att_a1, "category_id": std_cat.id},
            {"attendee_profile_id": att_a2, "category_id": vip_cat.id},
        ],
    }
    r1 = client.post("/api/v1/reservations", headers=idem_headers, json=payload)
    assert r1.status_code == 201
    res_body = r1.json()
    assert res_body["status"] == "pending_payment"
    expected_total = Decimal(str(std_cat.demo_price_usd)) + Decimal(str(vip_cat.demo_price_usd))
    assert Decimal(res_body["total_amount_usd"]) == expected_total

    # Replay with same idempotency key returns same reservation without double-decrement
    r1_replay = client.post("/api/v1/reservations", headers=idem_headers, json=payload)
    assert r1_replay.status_code == 201
    assert r1_replay.json()["id"] == res_body["id"]

    # Reuse of same idempotency key with different payload -> 409
    r1_conflict = client.post(
        "/api/v1/reservations",
        headers=idem_headers,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_a1, "category_id": std_cat.id}]},
    )
    assert r1_conflict.status_code == 409

    # Duplicate claim for same attendee & match -> 409
    r_dup_claim = client.post(
        "/api/v1/reservations",
        headers=h_a,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_a1, "category_id": std_cat.id}]},
    )
    assert r_dup_claim.status_code == 409

    # Ownership isolation on GET
    assert client.get(f"/api/v1/reservations/{res_body['id']}", headers=h_b).status_code == 403
    assert client.get(f"/api/v1/reservations/{res_body['id']}", headers=h_a).status_code == 200

    # Inventory decremented once
    with SessionLocal() as db:
        inv_after = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == std_cat.id)
        )
        assert inv_after.available_count == initial_std - 1


def test_cancel_idempotency_expiration_and_claim_release(d_client) -> None:
    client, SessionLocal = d_client
    h_a = _register_login(client, "lifecycle_a@example.com")
    att_1 = _create_verified_attendee(client, h_a, "Fan One", "DOC-LC-001")
    att_2 = _create_verified_attendee(client, h_a, "Fan Two", "DOC-LC-002")

    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        orig_avail = inv.available_count

    created = client.post(
        "/api/v1/reservations",
        headers=h_a,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_1, "category_id": cat.id}]},
    ).json()

    # Cancel once -> restores inventory & releases claim
    c1 = client.post(f"/api/v1/reservations/{created['id']}/cancel", headers=h_a)
    assert c1.status_code == 200
    assert c1.json()["status"] == "cancelled"

    # Cancel again -> idempotent, no double inventory restore
    c2 = client.post(f"/api/v1/reservations/{created['id']}/cancel", headers=h_a)
    assert c2.status_code == 200
    assert c2.json()["status"] == "cancelled"

    with SessionLocal() as db:
        inv_after_cancel = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        assert inv_after_cancel.available_count == orig_avail
        claim = db.scalar(
            select(IdentityMatchClaim).where(IdentityMatchClaim.reservation_id == created["id"])
        )
        assert claim is not None
        assert claim.status == "released"

    # Expiration service test
    created_exp = client.post(
        "/api/v1/reservations",
        headers=h_a,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_2, "category_id": cat.id}]},
    ).json()

    with SessionLocal() as db:
        res_obj = db.scalar(select(Reservation).where(Reservation.id == created_exp["id"]))
        res_obj.expires_at = utc_now() - timedelta(minutes=1)
        db.commit()

        expired_cnt = expire_overdue_reservations(db)
        assert expired_cnt == 1
        assert expire_overdue_reservations(db) == 0

        inv_after_exp = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        assert inv_after_exp.available_count == orig_avail


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent reservation tests",
)
def test_postgres_concurrent_reservations_prevent_overselling(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-16-chars-2030")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    from backend.db.models import AttendeeProfile, IdentityVerification, User
    from backend.services.identity_service import compute_identity_fingerprint

    with SessionLocal() as db:
        seed_demo_catalog(db)
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        inv.available_count = 1
        db.commit()

        user_ids: list[int] = []
        attendee_ids: list[int] = []
        for idx in range(2):
            email = f"pg_conc_res_{idx}_{m1.id}@example.com"
            u = db.scalar(select(User).where(User.email == email))
            if u is None:
                u = User(email=email, password_hash="hashed_test_pw", role="fan", is_active=True)
                db.add(u)
                db.flush()
            fp = compute_identity_fingerprint(raw_identifier=f"PG-RES-DOC-{idx}-{m1.id}", nationality_code="MA")
            att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
            if att is None:
                att = AttendeeProfile(user_id=u.id, full_name=f"Conc Fan {idx}", nationality_code="MA", identity_hmac_hash=fp)
                db.add(att)
                db.flush()
                db.add(
                    IdentityVerification(
                        attendee_profile_id=att.id,
                        provider_ref_token=f"simver_pg_res_{idx}_{m1.id}",
                        status="verified",
                        verified_at=utc_now(),
                        expires_at=utc_now() + timedelta(hours=24),
                    )
                )
            db.commit()
            user_ids.append(u.id)
            attendee_ids.append(att.id)

        match_id = m1.id
        cat_id = cat.id

    def _attempt(user_id: int, att_id: int) -> bool:
        with SessionLocal() as s:
            u = s.scalar(select(User).where(User.id == user_id))
            try:
                create_reservation(
                    s,
                    current_user=u,
                    match_id=match_id,
                    items=[ReservationAttendeeInput(attendee_profile_id=att_id, category_id=cat_id)],
                )
                return True
            except Exception:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt, user_ids[0], attendee_ids[0])
        f2 = pool.submit(_attempt, user_ids[1], attendee_ids[1])
        results = [f1.result(), f2.result()]

    assert results.count(True) == 1
    assert results.count(False) == 1

    with SessionLocal() as db:
        inv_final = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == match_id, TicketInventory.category_id == cat_id)
        )
        assert inv_final.available_count == 0