from pathlib import Path
import numpy as np
import pandas as pd

SEED = 2030
RNG = np.random.default_rng(SEED)
OUT_DIR = Path("ml/datasets/synthetic")


def generate_fraud_transactions(n_rows: int = 50000) -> pd.DataFrame:
    # ~9% suspicious class rate for realistic imbalance benchmarking
    is_suspicious = RNG.binomial(1, 0.09, size=n_rows)

    tx_count_1h = np.empty(n_rows, dtype=np.int32)
    tx_count_24h = np.empty(n_rows, dtype=np.int32)
    failed_payments_24h = np.empty(n_rows, dtype=np.int32)
    avg_seconds_between_tx = np.empty(n_rows, dtype=np.float64)
    account_age_days = np.empty(n_rows, dtype=np.int32)
    ticket_qty = np.empty(n_rows, dtype=np.int32)
    shared_signal_accounts = np.empty(n_rows, dtype=np.int32)
    is_high_demand_match = np.empty(n_rows, dtype=np.int32)

    normal_mask = is_suspicious == 0
    susp_mask = is_suspicious == 1
    n_norm = int(normal_mask.sum())
    n_susp = int(susp_mask.sum())

    # Normal fan purchasing behavior
    tx_count_1h[normal_mask] = RNG.integers(1, 4, size=n_norm)
    tx_count_24h[normal_mask] = np.maximum(
        tx_count_1h[normal_mask],
        RNG.integers(1, 6, size=n_norm),
    )
    failed_payments_24h[normal_mask] = RNG.choice([0, 0, 0, 1, 2], size=n_norm, p=[0.65, 0.15, 0.10, 0.07, 0.03])
    avg_seconds_between_tx[normal_mask] = np.round(RNG.uniform(180.0, 7200.0, size=n_norm), 1)
    account_age_days[normal_mask] = RNG.integers(7, 1095, size=n_norm)
    ticket_qty[normal_mask] = RNG.choice([1, 2, 3, 4], size=n_norm, p=[0.25, 0.45, 0.18, 0.12])
    shared_signal_accounts[normal_mask] = RNG.choice([1, 2, 3], size=n_norm, p=[0.80, 0.15, 0.05])
    is_high_demand_match[normal_mask] = RNG.binomial(1, 0.35, size=n_norm)

    # Suspicious / bot-like burst behavior (still requires human review in MIDAAN)
    tx_count_1h[susp_mask] = RNG.integers(4, 22, size=n_susp)
    tx_count_24h[susp_mask] = np.maximum(
        tx_count_1h[susp_mask],
        RNG.integers(5, 45, size=n_susp),
    )
    failed_payments_24h[susp_mask] = RNG.integers(2, 12, size=n_susp)
    avg_seconds_between_tx[susp_mask] = np.round(RNG.uniform(1.5, 45.0, size=n_susp), 1)
    account_age_days[susp_mask] = RNG.integers(0, 21, size=n_susp)
    ticket_qty[susp_mask] = RNG.choice([3, 4, 6, 8, 10], size=n_susp, p=[0.15, 0.25, 0.25, 0.20, 0.15])
    shared_signal_accounts[susp_mask] = RNG.integers(3, 15, size=n_susp)
    is_high_demand_match[susp_mask] = RNG.binomial(1, 0.70, size=n_susp)

    categories = RNG.choice(["Standard", "Premium", "VIP"], size=n_rows, p=[0.62, 0.26, 0.12])
    tx_ids = [f"TX-{100000 + i}" for i in range(n_rows)]

    df = pd.DataFrame({
        "tx_id": tx_ids,
        "tx_count_1h": tx_count_1h,
        "tx_count_24h": tx_count_24h,
        "failed_payments_24h": failed_payments_24h,
        "avg_seconds_between_tx": avg_seconds_between_tx,
        "account_age_days": account_age_days,
        "ticket_qty": ticket_qty,
        "shared_signal_accounts": shared_signal_accounts,
        "category_tier": categories,
        "is_high_demand_match": is_high_demand_match,
        "is_suspicious": is_suspicious.astype(int),
        "data_origin": "synthetic_demo",
    })
    return df


if __name__ == "__main__":
    df = generate_fraud_transactions(50000)
    out_path = OUT_DIR / "fraud_transactions_50k.csv"
    df.to_csv(out_path, index=False)
    print(f"Saved {len(df)} rows to {out_path}")
    print("Class balance:\n", df["is_suspicious"].value_counts(normalize=True).round(4))
