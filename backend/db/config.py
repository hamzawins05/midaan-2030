from __future__ import annotations

import os
from dataclasses import dataclass


def _normalize_db_url(raw_url: str | None) -> str:
    if not raw_url:
        return "postgresql+psycopg://postgres:postgres@localhost:5432/midaan_2030"
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url.removeprefix("postgresql://")
    return raw_url


@dataclass(frozen=True)
class DatabaseSettings:
    database_url: str
    identity_pepper: str
    echo: bool = False

    @classmethod
    def from_env(cls) -> "DatabaseSettings":
        url = _normalize_db_url(
            os.getenv("MIDAAN_DATABASE_URL") or os.getenv("DATABASE_URL")
        )
        pepper = os.getenv("MIDAAN_IDENTITY_PEPPER", "")
        echo_raw = os.getenv("MIDAAN_DB_ECHO", "false").strip().lower()
        return cls(
            database_url=url,
            identity_pepper=pepper,
            echo=echo_raw in {"1", "true", "yes"},
        )
