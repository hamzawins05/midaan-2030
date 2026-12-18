from pathlib import Path
import numpy as np
import pandas as pd

SEED = 2030
RNG = np.random.default_rng(SEED)
PROC_DIR = Path("ml/datasets/processed")
OUT_DIR = Path("ml/datasets/synthetic")
OUT_DIR.mkdir(parents=True, exist_ok=True)

HOST_CITIES = [
    ("Casablanca", 108800),
    ("Tangier", 71000),
    ("Rabat", 63900),
    ("Fez", 49200),
    ("Agadir", 42800),
    ("Marrakech", 42800),
]

STAGE_MULTIPLIER = {
    "Group": 1.00,
    "Round of 32": 1.15,
    "Round of 16": 1.30,
    "Quarter-Final": 1.50,
    "Semi-Final": 1.72,
    "Final": 1.95,
}

CATEGORY_CONFIG = {
    "Standard": {"capacity_share": 0.65, "base_price_usd": 110.0},
    "Premium": {"capacity_share": 0.25, "base_price_usd": 290.0},
    "VIP": {"capacity_share": 0.10, "base_price_usd": 680.0},
}


def load_team_pool() -> list[str]:
    teams_path = PROC_DIR / "cleaned_wc_2026_teams.csv"
    if teams_path.exists():
        df = pd.read_csv(teams_path)
        if "team" in df.columns:
            teams = sorted(df["team"].dropna().astype(str).unique().tolist())
            if len(teams) >= 2:
                return teams
    return ["Morocco", "Spain", "Portugal", "Brazil", "Argentina", "France", "Japan", "Senegal"]


def generate_simulated_demand(n_demo_matches: int = 24) -> pd.DataFrame:
    teams = load_team_pool()
    stages = ["Group", "Group", "Group", "Round of 16", "Quarter-Final", "Semi-Final"]
    horizons = [180, 120, 90, 60, 30, 14, 7, 3, 1]

    rows = []
    for idx in range(1, n_demo_matches + 1):
        city, net_capacity = HOST_CITIES[(idx - 1) % len(HOST_CITIES)]
        stage = stages[(idx - 1) % len(stages)]
        team_a, team_b = RNG.choice(teams, size=2, replace=False)
        popularity_proxy = float(np.round(RNG.uniform(0.45, 1.0), 3))
        is_weekend = int(RNG.binomial(1, 0.45))

        for category, cfg in CATEGORY_CONFIG.items():
            cat_capacity = net_capacity * cfg["capacity_share"]
            price = cfg["base_price_usd"] * STAGE_MULTIPLIER[stage]

            for days_before in horizons:
                urgency = np.exp(-days_before / 50.0)
                weekend_boost = 1.08 if is_weekend else 1.00
                noise = float(RNG.normal(1.0, 0.07))
                simulated_demand = max(
                    0,
                    int(
                        round(
                            cat_capacity
                            * STAGE_MULTIPLIER[stage]
                            * popularity_proxy
                            * (0.22 + 0.98 * urgency)
                            * weekend_boost
                            * noise
                        )
                    ),
                )
                rows.append({
                    "demo_match_id": f"SIM-M{idx:02d}",
                    "team_home_demo": team_a,
                    "team_away_demo": team_b,
                    "host_city": city,
                    "reported_net_capacity": net_capacity,
                    "match_stage": stage,
                    "ticket_category": category,
                    "price_usd_demo": round(price, 2),
                    "days_before_match": days_before,
                    "is_weekend": is_weekend,
                    "popularity_proxy": popularity_proxy,
                    "simulated_ticket_demand": simulated_demand,
                    "is_demo": True,
                    "data_origin": "simulated_demo",
                })

    return pd.DataFrame(rows)


if __name__ == "__main__":
    demand_df = generate_simulated_demand(24)
    out_file = OUT_DIR / "demand_history_sim.csv"
    demand_df.to_csv(out_file, index=False)
    print(f"Saved {len(demand_df)} rows to {out_file}")
