from __future__ import annotations

import os
from alembic import command
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api.deps import get_db, require_admin
from backend.db.base import Base
from backend.db.models import User
from backend.db.seed_demo import seed_demo_catalog
from backend.main import app


@app.get("/api/v1/_test/admin-check", include_in_schema=False)
def _admin_check(_admin: User = Depends(require_admin)) -> dict:
    return {"admin": True, "role": _admin.role}


@pytest.fixture()
def sqlite_client():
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


def test_register_duplicate_login_me_profile_and_no_self_admin(sqlite_client) -> None:
    client, SessionLocal = sqlite_client

    # 1. Successful registration
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Salma.Fan@example.com",
            "password": "StrongPassword123",
            "full_name": "Salma Demo",
            "nationality_code": "MA",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["email"] == "salma.fan@example.com"
    assert reg_data["role"] == "fan"
    assert "password_hash" not in reg_data

    # Verify password was hashed (never stored plaintext)
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "salma.fan@example.com"))
        assert u is not None
        assert u.password_hash != "StrongPassword123"

    # 2. Duplicate email rejected
    dup = client.post(
        "/api/v1/auth/register",
        json={"email": "salma.fan@example.com", "password": "StrongPassword123"},
    )
    assert dup.status_code == 409

    # 3. Attempted self-promotion to admin rejected
    promo = client.post(
        "/api/v1/auth/register",
        json={"email": "adminwannabe@example.com", "password": "StrongPassword123", "role": "admin"},
    )
    assert promo.status_code == 422

    # 4. Invalid login rejected without disclosing email vs password
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "salma.fan@example.com", "password": "WrongPassword999"},
    )
    assert bad_login.status_code == 401

    # 5. Successful login + /me + profile update + PATCH role rejection
    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": "salma.fan@example.com", "password": "StrongPassword123"},
    )
    assert ok_login.status_code == 200
    token = ok_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "fan"

    patch_ok = client.patch(
        "/api/v1/users/me/profile",
        headers=headers,
        json={"display_name": "Salma Updated", "nationality_code": "FR"},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["display_name"] == "Salma Updated"
    assert patch_ok.json()["nationality_code"] == "FR"

    patch_role = client.patch(
        "/api/v1/users/me/profile",
        headers=headers,
        json={"role": "admin"},
    )
    assert patch_role.status_code == 422


def test_rbac_401_403_and_200_for_admin(sqlite_client) -> None:
    client, SessionLocal = sqlite_client

    # Unauthenticated -> 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/_test/admin-check").status_code == 401

    # Fan -> 403
    client.post(
        "/api/v1/auth/register",
        json={"email": "regularfan@example.com", "password": "FanPassword123"},
    )
    fan_token = client.post(
        "/api/v1/auth/login",
        json={"email": "regularfan@example.com", "password": "FanPassword123"},
    ).json()["access_token"]
    assert client.get(
        "/api/v1/_test/admin-check",
        headers={"Authorization": f"Bearer {fan_token}"},
    ).status_code == 403

    # Admin -> 200
    with SessionLocal() as db:
        with db.begin():
            u = db.scalar(select(User).where(User.email == "regularfan@example.com"))
            assert u is not None
            u.role = "admin"

    admin_token = client.post(
        "/api/v1/auth/login",
        json={"email": "regularfan@example.com", "password": "FanPassword123"},
    ).json()["access_token"]
    admin_res = client.get(
        "/api/v1/_test/admin-check",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["admin"] is True


def test_catalog_endpoints_filters_pagination_and_404(sqlite_client) -> None:
    client, _ = sqlite_client

    matches = client.get("/api/v1/matches")
    assert matches.status_code == 200
    body = matches.json()
    assert body["total"] == 4
    assert body["is_demo_data"] is True

    filtered = client.get("/api/v1/matches", params={"city": "Casablanca", "stage": "Group", "limit": 1, "offset": 0})
    assert filtered.status_code == 200
    assert len(filtered.json()["items"]) == 1

    match_id = body["items"][0]["id"]
    detail = client.get(f"/api/v1/matches/{match_id}")
    assert detail.status_code == 200
    assert detail.json()["match_code"] == "MIDAAN-DEMO-01"

    assert client.get("/api/v1/matches/999999").status_code == 404

    stadiums = client.get("/api/v1/stadiums", params={"limit": 3, "offset": 0})
    assert stadiums.status_code == 200
    assert len(stadiums.json()["items"]) == 3

    inv = client.get(f"/api/v1/matches/{match_id}/inventory")
    assert inv.status_code == 200
    assert len(inv.json()["categories"]) == 3
    assert all(c["available_count"] <= c["total_allocatable"] for c in inv.json()["categories"])


@pytest.mark.skipif(
    not os.getenv("MIDAAN_TEST_POSTGRES_URL"),
    reason="Set MIDAAN_TEST_POSTGRES_URL to run PostgreSQL idempotent seeder & API tests",
)
def test_postgres_idempotent_seeder_and_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["MIDAAN_TEST_POSTGRES_URL"]
    monkeypatch.setenv("MIDAAN_DATABASE_URL", pg_url)

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", pg_url)
    command.upgrade(cfg, "head")

    engine = create_engine(pg_url, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with SessionLocal() as db:
        first_run = seed_demo_catalog(db)
        assert first_run["matches"]["inserted"] == 4
        second_run = seed_demo_catalog(db)
        assert second_run["matches"]["inserted"] == 0
        assert second_run["matches"]["skipped"] == 4