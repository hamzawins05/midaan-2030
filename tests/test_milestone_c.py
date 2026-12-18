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
    AttendeeProfile,
    AuditLog,
    IdentityVerification,
    Match,
    Reservation,
    ReservationAttendee,
    Stadium,
    Team,
    Ticket,
    TicketCategory,
    User,
)
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app
from backend.services.identity_claim_service import (
    ClaimEligibilityError,
    DuplicateClaimError,
    acquire_identity_match_claim,
    release_identity_match_claim,
)
from backend.services.identity_service import IdentityConfigurationError, compute_identity_fingerprint


@pytest.fixture()
def c_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "test-pepper-at-least-16-chars-2030")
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


def _auth_header(client: TestClient, email: str, password: str = "FanPass123") -> dict[str, str]:
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    token = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_missing_pepper_fails_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MIDAAN_IDENTITY_PEPPER", raising=False)
    with pytest.raises(IdentityConfigurationError):
        compute_identity_fingerprint(raw_identifier="AB123456", nationality_code="MA")


def test_attendee_ownership_privacy_verification_and_duplicate_identity(c_client) -> None:
    client, SessionLocal = c_client
    h1 = _auth_header(client, "usera@example.com")
    h2 = _auth_header(client, "userb@example.com")

    r1 = client.post(
        "/api/v1/attendees",
        headers=h1,
        json={
            "full_name": "Attendee One",
            "nationality_code": "MA",
            "identity_document_ref": "PASS-999-MA",
        },
    )
    assert r1.status_code == 201
    att1 = r1.json()
    assert att1["verification_status"] == "pending"
    assert "identity_hmac_hash" not in att1
    assert "provider_ref_token" not in att1

    r_dup = client.post(
        "/api/v1/attendees",
        headers=h2,
        json={
            "full_name": "Same Person Different Account",
            "nationality_code": "MA",
            "identity_document_ref": "pass-999-ma",
        },
    )
    assert r_dup.status_code == 409

    assert client.get(f"/api/v1/attendees/{att1['id']}", headers=h2).status_code == 403

    lst = client.get("/api/v1/attendees", headers=h1)
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    bad_patch = client.patch(
        f"/api/v1/attendees/{att1['id']}",
        headers=h1,
        json={"verification_status": "verified"},
    )
    assert bad_patch.status_code == 422

    bad_create = client.post(
        "/api/v1/attendees",
        headers=h1,
        json={"full_name": "X", "nationality_code": "M", "identity_document_ref": "12"},
    )
    assert bad_create.status_code == 422

    ver = client.post(
        f"/api/v1/attendees/{att1['id']}/verify",
        headers=h1,
        json={"simulated_outcome": "verified", "expires_in_minutes": 60},
    )
    assert ver.status_code == 200
    assert ver.json()["verification_status"] == "verified"

    with SessionLocal() as db:
        audits = db.scalars(select(AuditLog)).all()
        actions = {a.action for a in audits}
        assert "attendee_profile_created" in actions
        assert "verification_succeeded" in actions
        for a in audits:
            assert "PASS-999-MA" not in a.details_json


def test_claim_rules_verification_states_release_and_active_ticket(c_client) -> None:
    client, SessionLocal = c_client
    h1 = _auth_header(client, "claimer@example.com")

    att_pending = client.post(
        "/api/v1/attendees",
        headers=h1,
        json={"full_name": "Pending Fan", "nationality_code": "MA", "identity_document_ref": "DOC-PEND-1"},
    ).json()

    att_ver = client.post(
        "/api/v1/attendees",
        headers=h1,
        json={"full_name": "Verified Fan", "nationality_code": "MA", "identity_document_ref": "DOC-VER-1"},
    ).json()
    client.post(
        f"/api/v1/attendees/{att_ver['id']}/verify",
        headers=h1,
        json={"simulated_outcome": "verified", "expires_in_minutes": 60},
    )

    with SessionLocal() as db:
        matches = db.scalars(select(Match).order_by(Match.id.asc())).all()
        m1, m2 = matches[0], matches[1]

        with pytest.raises(ClaimEligibilityError):
            acquire_identity_match_claim(db, attendee_profile_id=att_pending["id"], match_id=m1.id)

        c1 = acquire_identity_match_claim(db, attendee_profile_id=att_ver["id"], match_id=m1.id)
        assert c1.status == "active"

        with pytest.raises(DuplicateClaimError):
            acquire_identity_match_claim(db, attendee_profile_id=att_ver["id"], match_id=m1.id)

        c_m2 = acquire_identity_match_claim(db, attendee_profile_id=att_ver["id"], match_id=m2.id)
        assert c_m2.status == "active"

        release_identity_match_claim(db, claim_id=c1.id, reason="cancelled")
        c1_reacquired = acquire_identity_match_claim(db, attendee_profile_id=att_ver["id"], match_id=m1.id)
        assert c1_reacquired.status == "active"

    att_exp = client.post(
        "/api/v1/attendees",
        headers=h1,
        json={"full_name": "Expired Fan", "nationality_code": "MA", "identity_document_ref": "DOC-EXP-1"},
    ).json()
    client.post(
        f"/api/v1/attendees/{att_exp['id']}/verify",
        headers=h1,
        json={"simulated_outcome": "expired"},
    )
    with SessionLocal() as db:
        m3 = db.scalars(select(Match).order_by(Match.id.asc())).all()[2]
        with pytest.raises(ClaimEligibilityError):
            acquire_identity_match_claim(db, attendee_profile_id=att_exp["id"], match_id=m3.id)

        u = db.scalar(select(User))
        cat = db.scalar(select(TicketCategory).where(TicketCategory.match_id == m3.id))
        res = Reservation(
            purchaser_user_id=u.id,
            match_id=m3.id,
            status="confirmed",
            total_amount_usd=Decimal("95.00"),
            expires_at=utc_now() + timedelta(minutes=15),
        )
        db.add(res)
        db.flush()
        ra = ReservationAttendee(
            reservation_id=res.id,
            category_id=cat.id,
            attendee_profile_id=att_ver["id"],
            unit_price_usd=Decimal("95.00"),
            status="issued",
        )
        db.add(ra)
        db.flush()
        tkt = Ticket(
            ticket_code="TCK-M3-1",
            reservation_attendee_id=ra.id,
            match_id=m3.id,
            attendee_profile_id=att_ver["id"],
            status="active",
            qr_nonce="nonce-m3-1",
            qr_signature="sig-m3-1",
            qr_active=True,
        )
        db.add(tkt)
        db.commit()

        with pytest.raises(DuplicateClaimError):
            acquire_identity_match_claim(db, attendee_profile_id=att_ver["id"], match_id=m3.id)


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL concurrent duplicate-claim test",
)
def test_postgres_concurrent_duplicate_claim_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)
    monkeypatch.setenv("MIDAAN_IDENTITY_PEPPER", "pg-test-pepper-at-least-16-chars-2030")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        seed_demo_catalog(db)
        fp = compute_identity_fingerprint(raw_identifier="PG-CONC-99", nationality_code="MA")
        att = db.scalar(select(AttendeeProfile).where(AttendeeProfile.identity_hmac_hash == fp))
        if att is None:
            att = AttendeeProfile(full_name="Concurrent Fan", nationality_code="MA", identity_hmac_hash=fp)
            db.add(att)
            db.flush()
            ver = IdentityVerification(
                attendee_profile_id=att.id,
                provider_ref_token="simver_conc_99",
                status="verified",
                verified_at=utc_now(),
                expires_at=utc_now() + timedelta(hours=24),
            )
            db.add(ver)
            db.commit()
        att_id = att.id
        match_id = db.scalar(select(Match.id).order_by(Match.id.asc()))

    def _try_claim() -> bool:
        with SessionLocal() as s:
            try:
                acquire_identity_match_claim(s, attendee_profile_id=att_id, match_id=match_id)
                return True
            except DuplicateClaimError:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_try_claim)
        f2 = pool.submit(_try_claim)
        outcomes = [f1.result(), f2.result()]

    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 1