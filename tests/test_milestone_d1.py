from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db
from backend.db.base import Base, utc_now
from backend.db.models import (
    AttendeeProfile,
    IdentityVerification,
    Match,
    Reservation,
    ReservationIdempotencyKey,
    TicketCategory,
    TicketInventory,
    User,
)
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app
from backend.schemas.reservation import ReservationAttendeeInput
from backend.services.identity_service import compute_identity_fingerprint
from backend.services.reservation_service import (
    cancel_reservation,
    create_reservation,
    expire_overdue_reservations,
)


@pytest.fixture()
def d1_client(monkeypatch: pytest.MonkeyPatch):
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


def test_expired_reservation_cannot_double_restore_inventory_on_cancel(d1_client) -> None:
    client, SessionLocal = d1_client
    headers = _register_login(client, "d1_exp_cancel@example.com")
    att_id = _create_verified_attendee(client, headers, "Fan Exp", "DOC-D1-EXP-1")

    with SessionLocal() as db:
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        orig_avail = inv.available_count

    created = client.post(
        "/api/v1/reservations",
        headers=headers,
        json={"match_id": m1.id, "items": [{"attendee_profile_id": att_id, "category_id": cat.id}]},
    )
    assert created.status_code == 201
    res_id = created.json()["id"]

    with SessionLocal() as db:
        res_obj = db.scalar(select(Reservation).where(Reservation.id == res_id))
        res_obj.expires_at = utc_now() - timedelta(minutes=5)
        db.commit()

        assert expire_overdue_reservations(db) == 1
        inv_after_exp = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        assert inv_after_exp.available_count == orig_avail

    # Attempting cancel on already-expired reservation must NOT double-restore inventory
    cancel_after_exp = client.post(f"/api/v1/reservations/{res_id}/cancel", headers=headers)
    assert cancel_after_exp.status_code == 200
    assert cancel_after_exp.json()["status"] == "expired"

    with SessionLocal() as db:
        inv_final = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        assert inv_final.available_count == orig_avail
        res_final = db.scalar(select(Reservation).where(Reservation.id == res_id))
        assert res_final.inventory_restored is True


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL migration & concurrency hardening tests",
)
def test_postgres_migration_roundtrip_and_concurrent_hardening(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-32-chars-2030-midaan")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)

    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url, future=True)
    insp = inspect(engine)
    assert "reservation_idempotency_keys" in insp.get_table_names()
    res_cols = {c["name"] for c in insp.get_columns("reservations")}
    assert "inventory_restored" in res_cols

    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as db:
        seed_demo_catalog(db)
        m1 = db.scalar(select(Match).order_by(Match.id.asc()))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m1.id).order_by(TicketCategory.id.asc()))
        inv = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == m1.id, TicketInventory.category_id == cat.id)
        )
        inv.available_count = 5
        db.commit()

        email = "pg_d1_idem@example.com"
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            u = User(email=email, password_hash="hashed_test_pw", role="fan", is_active=True)
            db.add(u)
            db.flush()

        fp = compute_identity_fingerprint(raw_identifier="PG-D1-IDEM-01", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(user_id=u.id, full_name="D1 Idem Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            db.add(
                IdentityVerification(
                    attendee_profile_id=att.id,
                    provider_ref_token="simver_pg_d1_idem_01",
                    status="verified",
                    verified_at=utc_now(),
                    expires_at=utc_now() + timedelta(hours=24),
                )
            )
        db.commit()
        user_id, att_id, match_id, cat_id = u.id, att.id, m1.id, cat.id

    idem_key = "pg-concurrent-key-9001"
    req_items = [ReservationAttendeeInput(attendee_profile_id=att_id, category_id=cat_id)]

    def _race_same_key() -> int:
        with SessionLocal() as s:
            user_obj = s.scalar(select(User).where(User.id == user_id))
            r = create_reservation(
                s,
                current_user=user_obj,
                match_id=match_id,
                items=req_items,
                idempotency_key=idem_key,
            )
            return r.id

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_race_same_key)
        f2 = pool.submit(_race_same_key)
        ids = [f1.result(), f2.result()]

    assert ids[0] == ids[1]

    with SessionLocal() as db:
        inv_after = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == match_id, TicketInventory.category_id == cat_id)
        )
        assert inv_after.available_count == 4
        idem_count = db.scalar(
            select(ReservationIdempotencyKey).where(
                ReservationIdempotencyKey.user_id == user_id,
                ReservationIdempotencyKey.idempotency_key == idem_key,
            )
        )
        assert idem_count is not None

        # Concurrent cancel and expire on the same pending reservation must restore inventory only once
        res_obj = db.scalar(select(Reservation).where(Reservation.id == ids[0]))
        res_obj.expires_at = utc_now() - timedelta(minutes=1)
        db.commit()

    def _do_cancel() -> None:
        with SessionLocal() as s:
            u_obj = s.scalar(select(User).where(User.id == user_id))
            cancel_reservation(s, reservation_id=ids[0], current_user=u_obj)

    def _do_expire() -> None:
        with SessionLocal() as s:
            expire_overdue_reservations(s)

    with ThreadPoolExecutor(max_workers=2) as pool:
        c_fut = pool.submit(_do_cancel)
        e_fut = pool.submit(_do_expire)
        c_fut.result()
        e_fut.result()

    with SessionLocal() as db:
        inv_restored = db.scalar(
            select(TicketInventory).where(TicketInventory.match_id == match_id, TicketInventory.category_id == cat_id)
        )
        assert inv_restored.available_count == 5
        final_res = db.scalar(select(Reservation).where(Reservation.id == ids[0]))
        assert final_res.inventory_restored is True