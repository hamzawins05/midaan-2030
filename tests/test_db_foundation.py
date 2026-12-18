from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.db import (
    AttendeeProfile,
    Base,
    DatabaseSettings,
    IdentityMatchClaim,
    Match,
    Payment,
    QRValidation,
    Refund,
    Reservation,
    ReservationAttendee,
    Stadium,
    Team,
    Ticket,
    TicketCategory,
    TicketInventory,
    User,
    utc_now,
)


def test_models_import_and_metadata_tables() -> None:
    expected_tables = {
        "users",
        "attendee_profiles",
        "identity_verifications",
        "teams",
        "stadiums",
        "matches",
        "ticket_categories",
        "ticket_inventory",
        "reservations",
        "reservation_attendees",
        "identity_match_claims",
        "payments",
        "tickets",
        "ticket_transfers",
        "refunds",
        "qr_validations",
        "fraud_assessments",
        "demand_forecasts",
        "ai_conversations",
        "audit_logs",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))


def test_database_settings_reads_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MIDAAN_DATABASE_URL", "postgresql://demo_user:demo_pass@localhost:5432/midaan_test")
    monkeypatch.setenv("MIDAAN_DB_ECHO", "true")
    cfg = DatabaseSettings.from_env()
    assert cfg.database_url == "postgresql+psycopg://demo_user:demo_pass@localhost:5432/midaan_test"
    assert cfg.echo is True


def test_sqlite_check_constraints_and_payment_refund_uniqueness() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, future=True)

    with SessionLocal() as db:
        t1 = Team(code="MAR", name="Demo Team A", data_origin="demo_reference")
        t2 = Team(code="ESP", name="Demo Team B", data_origin="demo_reference")
        st = Stadium(name="Demo Stadium", city="Casablanca", reported_net_capacity=108800, data_origin="demo_reference")
        db.add_all([t1, t2, st])
        db.flush()

        m = Match(
            match_code="DEMO-M01",
            stadium_id=st.id,
            home_team_id=t1.id,
            away_team_id=t2.id,
            stage="Group",
            kickoff_at=utc_now() + timedelta(days=30),
            data_origin="demo_reference",
        )
        db.add(m)
        db.flush()

        cat = TicketCategory(match_id=m.id, code="Standard", demo_price_usd=Decimal("110.00"))
        db.add(cat)
        db.flush()

        inv = TicketInventory(match_id=m.id, category_id=cat.id, total_allocatable=100, available_count=100)
        db.add(inv)
        db.commit()

        inv.available_count = -1
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        u = User(email="fan@example.com", password_hash="hashed_pw", role="fan")
        att = AttendeeProfile(full_name="Fan One", nationality_code="MA", identity_hmac_hash="hmac_1")
        db.add_all([u, att])
        db.flush()

        res = Reservation(
            purchaser_user_id=u.id,
            match_id=m.id,
            status="confirmed",
            total_amount_usd=Decimal("110.00"),
            expires_at=utc_now() + timedelta(minutes=15),
        )
        db.add(res)
        db.flush()

        ra = ReservationAttendee(
            reservation_id=res.id,
            category_id=cat.id,
            attendee_profile_id=att.id,
            unit_price_usd=Decimal("110.00"),
            status="issued",
        )
        db.add(ra)
        db.flush()

        pay = Payment(
            reservation_id=res.id,
            idempotency_key="idem-key-001",
            simulation_mode="simulated_only",
            amount_usd=Decimal("110.00"),
            status="succeeded",
        )
        db.add(pay)
        db.flush()

        tkt = Ticket(
            ticket_code="TCK-001",
            reservation_attendee_id=ra.id,
            match_id=m.id,
            attendee_profile_id=att.id,
            status="active",
            qr_nonce="nonce-001",
            qr_signature="sig-001",
            qr_active=True,
        )
        db.add(tkt)
        db.commit()

        dup_pay = Payment(
            reservation_id=res.id,
            idempotency_key="idem-key-001",
            simulation_mode="simulated_only",
            amount_usd=Decimal("110.00"),
            status="succeeded",
        )
        db.add(dup_pay)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        ref1 = Refund(
            ticket_id=tkt.id,
            payment_id=pay.id,
            return_operation_key="ret-op-001",
            policy_code="DEMO_STD",
            refund_amount_usd=Decimal("110.00"),
            status="processed",
        )
        db.add(ref1)
        db.commit()

        ref2 = Refund(
            ticket_id=tkt.id,
            payment_id=pay.id,
            return_operation_key="ret-op-001",
            policy_code="DEMO_STD",
            refund_amount_usd=Decimal("110.00"),
            status="processed",
        )
        db.add(ref2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL migration & partial unique index tests",
)
def test_postgres_alembic_upgrade_downgrade_and_partial_indexes(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url, future=True)
    assert "tickets" in inspect(engine).get_table_names()

    SessionLocal = sessionmaker(bind=engine, future=True)
    with SessionLocal() as db:
        t1 = Team(code="T01", name="Team 1", data_origin="demo_reference")
        t2 = Team(code="T02", name="Team 2", data_origin="demo_reference")
        st = Stadium(name="Venue 1", city="Casablanca", reported_net_capacity=108800, data_origin="demo_reference")
        db.add_all([t1, t2, st])
        db.flush()
        m = Match(
            match_code="M-TEST-1",
            stadium_id=st.id,
            home_team_id=t1.id,
            away_team_id=t2.id,
            stage="Group",
            kickoff_at=datetime.now(timezone.utc) + timedelta(days=20),
            data_origin="demo_reference",
        )
        u = User(email="pgfan@example.com", password_hash="hash", role="fan")
        att = AttendeeProfile(full_name="Attendee A", nationality_code="MA", identity_hmac_hash="pg_hmac_a")
        db.add_all([m, u, att])
        db.flush()

        res1 = Reservation(
            purchaser_user_id=u.id,
            match_id=m.id,
            status="pending_payment",
            total_amount_usd=Decimal("110.00"),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        res2 = Reservation(
            purchaser_user_id=u.id,
            match_id=m.id,
            status="pending_payment",
            total_amount_usd=Decimal("110.00"),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        db.add_all([res1, res2])
        db.flush()

        c1 = IdentityMatchClaim(attendee_profile_id=att.id, match_id=m.id, reservation_id=res1.id, status="active")
        db.add(c1)
        db.commit()

        c2 = IdentityMatchClaim(attendee_profile_id=att.id, match_id=m.id, reservation_id=res2.id, status="active")
        db.add(c2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        cat = TicketCategory(match_id=m.id, code="Standard", demo_price_usd=Decimal("110.00"))
        db.add(cat)
        db.flush()
        ra = ReservationAttendee(
            reservation_id=res1.id,
            category_id=cat.id,
            attendee_profile_id=att.id,
            unit_price_usd=Decimal("110.00"),
            status="issued",
        )
        db.add(ra)
        db.flush()

        tkt1 = Ticket(
            ticket_code="PG-TCK-1",
            reservation_attendee_id=ra.id,
            match_id=m.id,
            attendee_profile_id=att.id,
            status="active",
            qr_nonce="pg-nonce-1",
            qr_signature="pg-sig-1",
            qr_active=True,
        )
        db.add(tkt1)
        db.commit()

        tkt2 = Ticket(
            ticket_code="PG-TCK-2",
            reservation_attendee_id=ra.id,
            match_id=m.id,
            attendee_profile_id=att.id,
            status="active",
            qr_nonce="pg-nonce-2",
            qr_signature="pg-sig-2",
            qr_active=True,
        )
        db.add(tkt2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        scan1 = QRValidation(ticket_id=tkt1.id, gate_code="GATE-A", outcome="admitted")
        db.add(scan1)
        db.commit()

        scan2 = QRValidation(ticket_id=tkt1.id, gate_code="GATE-A", outcome="admitted")
        db.add(scan2)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    command.downgrade(cfg, "base")
    assert "tickets" not in inspect(engine).get_table_names()
