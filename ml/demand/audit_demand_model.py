from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

RANDOM_SEED = 2030
DATA_PATH = Path("ml/datasets/synthetic/demand_history_sim.csv")
ORIG_EVAL_PATH = Path("ml/artifacts/demand/evaluation_results.json")
AUDIT_DIR = Path("ml/artifacts/demand/audit")
REPORT_PATH = Path("ml/demand/DEMAND_FORECASTING_REPORT.md")

TARGET_COL = "simulated_ticket_demand"
GROUP_COL = "demo_match_id"
DROP_COLS = ["demo_match_id", "team_home_demo", "team_away_demo", "is_demo", "data_origin"]

NUMERIC_COLS = [
    "reported_net_capacity",
    "price_usd_demo",
    "days_before_match",
    "is_weekend",
    "popularity_proxy",
]
CATEGORICAL_COLS = [
    "host_city",
    "match_stage",
    "ticket_category",
]


def build_preprocessor() -> ColumnTransformer:
    num_pipe = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    cat_pipe = Pipeline(steps=[
        ("imputer", SimpleImputer(strategy="most_frequent")),
        ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    return ColumnTransformer(transformers=[
        ("num", num_pipe, NUMERIC_COLS),
        ("cat", cat_pipe, CATEGORICAL_COLS),
    ])


def metrics_dict(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 4),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Missing dataset: {DATA_PATH}")

    df = pd.read_csv(DATA_PATH)
    feature_cols = [c for c in df.columns if c not in DROP_COLS + [TARGET_COL]]
    X = df[feature_cols].copy()
    y = df[TARGET_COL].astype(float).to_numpy()
    groups = df[GROUP_COL].astype(str).to_numpy()

    # 1. Verify group overlap check
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_SEED)
    train_val_idx, test_idx = next(gss.split(X, y, groups=groups))
    train_val_groups = set(groups[train_val_idx])
    test_groups = set(groups[test_idx])
    overlap_groups = sorted(train_val_groups.intersection(test_groups))

    # 2. GroupKFold (k=6 across 24 demo matches -> 4 matches per fold)
    n_groups = len(np.unique(groups))
    n_splits = min(6, n_groups)
    gkf = GroupKFold(n_splits=n_splits)

    oof_preds = np.zeros(len(df), dtype=np.float64)
    fold_scores: list[dict[str, Any]] = []
    perm_importances_accum: list[np.ndarray] = []

    for fold_id, (tr_idx, va_idx) in enumerate(gkf.split(X, y, groups=groups), start=1):
        tr_g = set(groups[tr_idx])
        va_g = set(groups[va_idx])
        assert len(tr_g.intersection(va_g)) == 0, f"Group leakage detected in fold {fold_id}"

        pipe = Pipeline(steps=[
            ("prep", build_preprocessor()),
            ("reg", RandomForestRegressor(
                n_estimators=250,
                max_depth=14,
                min_samples_leaf=2,
                random_state=RANDOM_SEED,
                n_jobs=-1,
            )),
        ])
        pipe.fit(X.iloc[tr_idx], y[tr_idx])
        preds = np.clip(pipe.predict(X.iloc[va_idx]), 0.0, None)
        oof_preds[va_idx] = preds

        f_metrics = metrics_dict(y[va_idx], preds)
        fold_scores.append({
            "fold": fold_id,
            "val_groups_count": len(va_g),
            "val_rows": int(len(va_idx)),
            **f_metrics,
        })

        perm = permutation_importance(
            pipe,
            X.iloc[va_idx],
            y[va_idx],
            scoring="neg_root_mean_squared_error",
            n_repeats=10,
            random_state=RANDOM_SEED + fold_id,
            n_jobs=-1,
        )
        perm_importances_accum.append(perm.importances_mean)

    oof_overall = metrics_dict(y, oof_preds)
    mean_perm = np.mean(np.vstack(perm_importances_accum), axis=0)
    permutation_ranking = [
        {"feature": feature_cols[i], "mean_rmse_increase_when_permuted": round(float(mean_perm[i]), 4)}
        for i in np.argsort(mean_perm)[::-1]
    ]

    # Capacity vs. potential demand audit check
    oversubscribed_rows = int((oof_preds > df["reported_net_capacity"].to_numpy()).sum())

    orig_eval: dict[str, Any] = {}
    if ORIG_EVAL_PATH.exists():
        orig_eval = json.loads(ORIG_EVAL_PATH.read_text(encoding="utf-8"))

    audit_payload = {
        "project": "MIDAAN 2030",
        "phase": "Phase 4 - Evaluation Audit (Pre-FastAPI)",
        "data_origin": "simulated_demo",
        "dataset_modified": False,
        "random_seed": RANDOM_SEED,
        "group_column": GROUP_COL,
        "group_shuffle_test_overlap_count": len(overlap_groups),
        "group_kfold_splits": n_splits,
        "group_kfold_fold_metrics": fold_scores,
        "group_kfold_oof_metrics": oof_overall,
        "permutation_importance_rmse_impact": permutation_ranking,
        "capacity_distinction_check": {
            "target_meaning": "Unconstrained simulated potential ticket demand (not remaining seat inventory)",
            "oof_predictions_exceeding_reported_net_capacity": oversubscribed_rows,
            "total_rows": int(len(df)),
        },
        "original_evaluation_snapshot": orig_eval,
    }

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    out_json = AUDIT_DIR / "audited_evaluation_results.json"
    out_json.write_text(json.dumps(audit_payload, indent=2), encoding="utf-8")

    report_lines = [
        "# MIDAAN 2030 — Phase 4 Ticket Demand Forecasting & Audit Report",
        "",
        "## 1. Dataset & Target-Generation Process (`simulated_demo`)",
        "- **Source file:** `ml/datasets/synthetic/demand_history_sim.csv` (`648` rows across `24` demo matches; **unmodified** during audit).",
        "- **Target variable:** `simulated_ticket_demand`, computed as `max(0, round(capacity_share * stage_multiplier * popularity_proxy * (0.22 + 0.98 * exp(-days_before_match / 50)) * weekend_boost * normal_noise))`.",
        "- **Leakage & Scientific Caveat:** `demo_match_id`, `team_home_demo`, `team_away_demo`, `is_demo`, and `data_origin` are excluded from model features. However, because the target comes from a synthetic formula on `simulated_demo` data, high `R²` reflects learnability of that simulation—not real 2030 ticketing demand or historical spectator attendance.",
        "",
        "## 2. Split Methodology & Intended Prediction Scope",
        "- **Grouping by `demo_match_id`:** Prevents rows from the same match from appearing across train and evaluation splits (`overlap_groups = 0` on split).",
        "- **Intended scope:** Targets **unseen match demand** across match stages, cities, categories, and lead times rather than within-match time-series extrapolation.",
        "",
        "## 3. Original vs. Audited GroupKFold Evaluation (`RandomForestRegressor`)",
        "- **Prior reported test metrics:** MAE = `2366.0904`, RMSE = `3789.7821`, R² = `0.9047`.",
        f"- **Audited {n_splits}-fold `GroupKFold` out-of-fold metrics:** MAE = `{oof_overall['mae']}`, RMSE = `{oof_overall['rmse']}`, R² = `{oof_overall['r2']}`.",
        "",
        "### Fold-by-Fold `GroupKFold` Results",
        "| Fold | Val Match Groups | Val Rows | MAE | RMSE | R² |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for fs in fold_scores:
        report_lines.append(
            f"| {fs['fold']} | {fs['val_groups_count']} | {fs['val_rows']} | {fs['mae']} | {fs['rmse']} | {fs['r2']} |"
        )

    report_lines.extend([
        "",
        "## 4. Permutation Importance & Capacity vs. Potential Demand",
        "| Feature | Mean RMSE Increase When Permuted |",
        "|---|---:|",
    ])
    for item in permutation_ranking:
        report_lines.append(f"| `{item['feature']}` | {item['mean_rmse_increase_when_permuted']} |")

    report_lines.extend([
        "",
        f"- **Potential demand vs. capacity:** `simulated_ticket_demand` estimates potential demand, not remaining seat inventory (`{oversubscribed_rows}/{len(df)}` out-of-fold predictions exceed `reported_net_capacity`, highlighting sell-out/oversubscription pressure).",
        "",
        "## 5. Limitations & Pre-Integration Status",
        "- Synthetic/simulated assumptions only; do not treat as official FIFA/2030 demand or live booking logs.",
        "- FastAPI integration remains held until you review and approve the audit output.",
    ])
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Audit complete. Saved {out_json} and updated {REPORT_PATH}.")


if __name__ == "__main__":
    main()
