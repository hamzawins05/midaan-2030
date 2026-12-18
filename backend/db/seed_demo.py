from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import hash_password
from backend.db.config import DatabaseSettings
from backend.db.models import (
    Match,
    Stadium,
    Team,
    TicketCategory,
    TicketInventory,
    User,
)
from backend.db.session import create_session_factory

DEMO_ORIGIN = "demo_reference"

DEMO_TEAMS: list[dict[str, str]] = [
    {"code": "MAR", "name": "Morocco (Demo Ref)"},
    {"code": "ESP", "name": "Spain (Demo Ref)"},
    {"code": "POR", "name": "Portugal (Demo Ref)"},
    {"code": "FRA", "name": "France (Demo Ref)"},
    {"code": "ARG", "name": "Argentina (Demo Ref)"},
    {"code": "BRA", "name": "Brazil (Demo Ref)"},
    {"code": "JPN", "name": "Japan (Demo Ref)"},
    {"code": "SEN", "name": "Senegal (Demo Ref)"},
]

DEMO_STADIUMS: list[dict[str, Any]] = [
    {"name": "Grand Casablanca Demo Arena", "city": "Casablanca", "reported_net_capacity": 108800},
    {"name": "Rabat Atlantic Demo Stadium", "city": "Rabat", "reported_net_capacity": 68700},
    {"name": "Tangier Strait Demo Stadium", "city": "Tangier", "reported_net_capacity": 75600},
    {"name": "Marrakech Atlas Demo Stadium", "city": "Marrakech", "reported_net_capacity": 45240},
    {"name": "Agadir Coast Demo Stadium", "city": "Agadir", "reported_net_capacity": 45480},
    {"name": "Fez Imperial Demo Stadium", "city": "Fez", "reported_net_capacity": 45000},
]


def _build_demo_matches(base_dt: datetime) -> list[dict[str, Any]]:
    return [
        {
            "match_code": "MIDAAN-DEMO-01",
            "stadium_name": "Grand Casablanca Demo Arena",
            "home_code": "MAR",
            "away_code": "ESP",
            "stage": "Group",
            "kickoff_at": base_dt + timedelta(days=14),
            "is_high_demand_demo": True,
            "categories": [
                ("Standard", Decimal("95.00"), 600, 520),
                ("Premium", Decimal("210.00"), 250, 190),
                ("VIP", Decimal("450.00"), 80, 55),
            ],
        },
        {
            "match_code": "MIDAAN-DEMO-02",
            "stadium_name": "Rabat Atlantic Demo Stadium",
            "home_code": "POR",
            "away_code": "SEN",
            "stage": "Group",
            "kickoff_at": base_dt + timedelta(days=16),
            "is_high_demand_demo": False,
            "categories": [
                ("Standard", Decimal("85.00"), 500, 460),
                ("Premium", Decimal("185.00"), 200, 175),
                ("VIP", Decimal("390.00"), 60, 48),
            ],
        },
        {
            "match_code": "MIDAAN-DEMO-03",
            "stadium_name": "Tangier Strait Demo Stadium",
            "home_code": "FRA",
            "away_code": "JPN",
            "stage": "Group",
            "kickoff_at": base_dt + timedelta(days=18),
            "is_high_demand_demo": False,
            "categories": [
                ("Standard", Decimal("90.00"), 550, 495),
                ("Premium", Decimal("195.00"), 220, 180),
                ("VIP", Decimal("410.00"), 70, 50),
            ],
        },
        {
            "match_code": "MIDAAN-DEMO-04",
            "stadium_name": "Marrakech Atlas Demo Stadium",
            "home_code": "ARG",
            "away_code": "BRA",
            "stage": "Quarter-Final",
            "kickoff_at": base_dt + timedelta(days=25),
            "is_high_demand_demo": True,
            "categories": [
                ("Standard", Decimal("140.00"), 400, 310),
                ("Premium", Decimal("290.00"), 180, 120),
                ("VIP", Decimal("580.00"), 50, 32),
            ],
        },
    ]


def compute_identity_hmac(raw_identifier: str, pepper: str | None = None) -> str:
    effective_pepper = pepper if pepper is not None else (os.getenv("MIDAAN_IDENTITY_PEPPER") or "midaan-local-demo-pepper")
    digest = hmac.new(effective_pepper.encode("utf-8"), raw_identifier.strip().encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()


def seed_demo_catalog(db: Session, base_dt: datetime | None = None) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {
        "teams": {"inserted": 0, "updated": 0, "skipped": 0},
        "stadiums": {"inserted": 0, "updated": 0, "skipped": 0},
        "matches": {"inserted": 0, "updated": 0, "skipped": 0},
        "ticket_categories": {"inserted": 0, "updated": 0, "skipped": 0},
        "ticket_inventory": {"inserted": 0, "updated": 0, "skipped": 0},
    }
    anchor = base_dt or datetime(2030, 6, 15, 18, 0, tzinfo=timezone.utc)

    with db.begin():
        team_by_code: dict[str, Team] = {}
        for t_data in DEMO_TEAMS:
            existing = db.scalar(select(Team).where(Team.code == t_data["code"]))
            if existing is None:
                row = Team(code=t_data["code"], name=t_data["name"], data_origin=DEMO_ORIGIN)
                db.add(row)
                db.flush()
                team_by_code[t_data["code"]] = row
                stats["teams"]["inserted"] += 1
            else:
                changed = False
                if existing.name != t_data["name"]:
                    existing.name = t_data["name"]
                    changed = True
                if existing.data_origin != DEMO_ORIGIN:
                    existing.data_origin = DEMO_ORIGIN
                    changed = True
                team_by_code[t_data["code"]] = existing
                if changed:
                    stats["teams"]["updated"] += 1
                else:
                    stats["teams"]["skipped"] += 1

        stadium_by_name: dict[str, Stadium] = {}
        for s_data in DEMO_STADIUMS:
            existing = db.scalar(select(Stadium).where(Stadium.name == s_data["name"]))
            if existing is None:
                row = Stadium(
                    name=s_data["name"],
                    city=s_data["city"],
                    reported_net_capacity=s_data["reported_net_capacity"],
                    data_origin=DEMO_ORIGIN,
                )
                db.add(row)
                db.flush()
                stadium_by_name[s_data["name"]] = row
                stats["stadiums"]["inserted"] += 1
            else:
                changed = False
                if existing.city != s_data["city"]:
                    existing.city = s_data["city"]
                    changed = True
                if existing.reported_net_capacity != s_data["reported_net_capacity"]:
                    existing.reported_net_capacity = s_data["reported_net_capacity"]
                    changed = True
                if existing.data_origin != DEMO_ORIGIN:
                    existing.data_origin = DEMO_ORIGIN
                    changed = True
                stadium_by_name[s_data["name"]] = existing
                if changed:
                    stats["stadiums"]["updated"] += 1
                else:
                    stats["stadiums"]["skipped"] += 1

        for m_data in _build_demo_matches(anchor):
            stadium = stadium_by_name[m_data["stadium_name"]]
            home_team = team_by_code[m_data["home_code"]]
            away_team = team_by_code[m_data["away_code"]]

            match = db.scalar(select(Match).where(Match.match_code == m_data["match_code"]))
            if match is None:
                match = Match(
                    match_code=m_data["match_code"],
                    stadium_id=stadium.id,
                    home_team_id=home_team.id,
                    away_team_id=away_team.id,
                    stage=m_data["stage"],
                    kickoff_at=m_data["kickoff_at"],
                    is_high_demand_demo=m_data["is_high_demand_demo"],
                    data_origin=DEMO_ORIGIN,
                )
                db.add(match)
                db.flush()
                stats["matches"]["inserted"] += 1
            else:
                changed = False
                for attr, val in [
                    ("stadium_id", stadium.id),
                    ("home_team_id", home_team.id),
                    ("away_team_id", away_team.id),
                    ("stage", m_data["stage"]),
                    ("kickoff_at", m_data["kickoff_at"]),
                    ("is_high_demand_demo", m_data["is_high_demand_demo"]),
                    ("data_origin", DEMO_ORIGIN),
                ]:
                    if getattr(match, attr) != val:
                        setattr(match, attr, val)
                        changed = True
                if changed:
                    stats["matches"]["updated"] += 1
                else:
                    stats["matches"]["skipped"] += 1

            for cat_code, price_usd, total_alloc, avail_cnt in m_data["categories"]:
                cat = db.scalar(
                    select(TicketCategory).where(
                        TicketCategory.match_id == match.id,
                        TicketCategory.code == cat_code,
                    )
                )
                if cat is None:
                    cat = TicketCategory(
                        match_id=match.id,
                        code=cat_code,
                        demo_price_usd=price_usd,
                    )
                    db.add(cat)
                    db.flush()
                    stats["ticket_categories"]["inserted"] += 1
                else:
                    if cat.demo_price_usd != price_usd:
                        cat.demo_price_usd = price_usd
                        stats["ticket_categories"]["updated"] += 1
                    else:
                        stats["ticket_categories"]["skipped"] += 1

                inv = db.scalar(
                    select(TicketInventory).where(
                        TicketInventory.match_id == match.id,
                        TicketInventory.category_id == cat.id,
                    )
                )
                if inv is None:
                    inv = TicketInventory(
                        match_id=match.id,
                        category_id=cat.id,
                        total_allocatable=total_alloc,
                        available_count=avail_cnt,
                        version=1,
                    )
                    db.add(inv)
                    stats["ticket_inventory"]["inserted"] += 1
                else:
                    stats["ticket_inventory"]["skipped"] += 1

    return stats


def bootstrap_local_admin(db: Session, email: str, password: str) -> str:
    if not email.strip() or not password or len(password) < 8:
        raise ValueError("Admin bootstrap requires a valid email and a password of at least 8 characters.")
    normalized_email = email.strip().lower()
    hashed = hash_password(password)
    with db.begin():
        existing = db.scalar(select(User).where(User.email == normalized_email))
        if existing is None:
            user = User(email=normalized_email, password_hash=hashed, role="admin", is_active=True)
            db.add(user)
            return "inserted"
        existing.role = "admin"
        existing.is_active = True
        existing.password_hash = hashed
        return "updated"


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic MIDAAN 2030 demo catalog seeder.")
    parser.add_argument("--bootstrap-admin-email", type=str, default=None, help="Optional local admin email")
    parser.add_argument("--bootstrap-admin-password", type=str, default=None, help="Optional local admin password")
    args = parser.parse_args()

    settings = DatabaseSettings.from_env()
    session_factory = create_session_factory()
    with session_factory() as db:
        summary = seed_demo_catalog(db)
        print("MIDAAN 2030 Demo Catalog Seed Summary:", summary)
        if args.bootstrap_admin_email or args.bootstrap_admin_password:
            pwd = args.bootstrap_admin_password or os.getenv("MIDAAN_BOOTSTRAP_ADMIN_PASSWORD", "")
            action = bootstrap_local_admin(db, args.bootstrap_admin_email or "", pwd)
            print(f"Local admin bootstrap ({args.bootstrap_admin_email}): {action}")


if __name__ == "__main__":
    main()