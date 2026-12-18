from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
import uuid

from backend.db.base import utc_now


@dataclass(frozen=True)
class SimulatedVerificationResult:
    provider_name: str
    provider_ref_token: str
    status: str  # "pending" | "verified" | "rejected" | "expired"
    verified_at: datetime | None
    expires_at: datetime | None
    is_simulated_prototype: bool = True


class IdentityVerificationProvider(ABC):
    @abstractmethod
    def evaluate(
        self,
        *,
        attendee_profile_id: int,
        simulated_outcome: str = "verified",
        expires_in_minutes: int | None = 1440,
    ) -> SimulatedVerificationResult:
        """Evaluate an attendee identity using a non-authoritative prototype provider."""


class SimulatedIdentityVerificationProvider(IdentityVerificationProvider):
    """Clearly labeled simulated verification adapter for MIDAAN 2030 academic testing."""

    PROVIDER_NAME = "midaan_simulated_prototype_v1"

    def evaluate(
        self,
        *,
        attendee_profile_id: int,
        simulated_outcome: str = "verified",
        expires_in_minutes: int | None = 1440,
    ) -> SimulatedVerificationResult:
        allowed = {"pending", "verified", "rejected", "expired"}
        if simulated_outcome not in allowed:
            raise ValueError(f"Unsupported simulated verification outcome: {simulated_outcome}")

        now = utc_now()
        ref_token = f"simver_{attendee_profile_id}_{uuid.uuid4().hex[:16]}"

        if simulated_outcome == "verified":
            ttl = expires_in_minutes if expires_in_minutes is not None else 1440
            return SimulatedVerificationResult(
                provider_name=self.PROVIDER_NAME,
                provider_ref_token=ref_token,
                status="verified",
                verified_at=now,
                expires_at=now + timedelta(minutes=ttl),
            )
        if simulated_outcome == "expired":
            return SimulatedVerificationResult(
                provider_name=self.PROVIDER_NAME,
                provider_ref_token=ref_token,
                status="expired",
                verified_at=now - timedelta(hours=2),
                expires_at=now - timedelta(minutes=5),
            )
        return SimulatedVerificationResult(
            provider_name=self.PROVIDER_NAME,
            provider_ref_token=ref_token,
            status=simulated_outcome,
            verified_at=None,
            expires_at=None,
        )