from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import os


class ReturnPolicyConfigurationError(Exception):
    """Raised when the configurable academic-demo return policy is misconfigured."""


@dataclass(frozen=True)
class SimulatedReturnPolicy:
    policy_code: str
    refund_rate: Decimal
    currency: str = "USD"
    simulation_mode: str = "simulated_only"
    is_demo_policy: bool = True
    disclaimer: str = (
        "Simulated academic-demo refund policy for MIDAAN 2030 prototype; "
        "no real money or financial settlement occurs."
    )


def get_active_return_policy() -> SimulatedReturnPolicy:
    policy_code = os.getenv("MIDAAN_RETURN_POLICY_CODE", "SIMULATED_DEMO_RETURN_V1").strip()
    if not policy_code:
        policy_code = "SIMULATED_DEMO_RETURN_V1"

    raw_rate = os.getenv("MIDAAN_RETURN_REFUND_RATE", "1.00").strip()
    try:
        rate = Decimal(raw_rate)
    except Exception as exc:
        raise ReturnPolicyConfigurationError(
            "MIDAAN_RETURN_REFUND_RATE must be a valid decimal."
        ) from exc

    if rate <= Decimal("0") or rate > Decimal("1"):
        raise ReturnPolicyConfigurationError(
            "MIDAAN_RETURN_REFUND_RATE must be strictly greater than 0 and at most 1.00."
        )

    currency = os.getenv("MIDAAN_RETURN_CURRENCY", "USD").strip().upper() or "USD"
    return SimulatedReturnPolicy(
        policy_code=policy_code,
        refund_rate=rate,
        currency=currency,
    )


def calculate_simulated_refund_amount(
    *,
    original_ticket_amount_usd: Decimal,
    remaining_refundable_payment_usd: Decimal,
    policy: SimulatedReturnPolicy,
) -> tuple[Decimal, Decimal]:
    """Return (original_amount_usd, simulated_refund_amount_usd) quantized to 2 decimals."""
    original_q = Decimal(str(original_ticket_amount_usd)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    remaining_q = Decimal(str(remaining_refundable_payment_usd)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )

    if original_q <= Decimal("0"):
        raise ValueError("Original ticket amount must be positive.")
    if remaining_q <= Decimal("0"):
        raise ValueError("No remaining refundable payment balance is available.")

    raw_refund = (original_q * policy.refund_rate).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    capped_refund = min(raw_refund, original_q, remaining_q).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    if capped_refund <= Decimal("0") or capped_refund > original_q:
        raise ValueError("Calculated simulated refund amount is outside valid bounds.")
    return original_q, capped_refund