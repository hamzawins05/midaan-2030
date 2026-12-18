from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

RANDOM_SEED = 2030
DATA_PATH = Path("ml/datasets/synthetic/demand_history_sim.csv")
ARTIFACT_DIR = Path("ml/artifacts/demand")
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


def inspect_demand_dataset(df: pd.DataFrame) -> dict[str, Any]:
    missing = {k: int(v) for k, v in df.isna().sum().items()}
    dup_rows = int(df.duplicated().sum())
    target_desc = df[TARGET_COL].describe().to_dict()
    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "dtypes": {k: str(v) for k, v in df.dtypes.items()},
        "missing_values": missing,
        "duplicate_rows": dup_rows,
        "unique_matches": int(df[GROUP_COL].nunique()) if GROUP_COL in df.columns else None,
        "target_summary": {k: round(float(v), 4) for k, v in target_desc.items()},
    }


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


def evaluate_regression(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 4),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Missing dataset: {DATA_PATH}. Run generate_demand_data.py first.")

    df = pd.read_csv(DATA_PATH)
    audit = inspect_demand_dataset(df)

    feature_cols = [c for c in df.columns if c not in DROP_COLS + [TARGET_COL]]
    X = df[feature_cols].copy()
    y = df[TARGET_COL].astype(float).to_numpy()
    groups = df[GROUP_COL].astype(str).to_numpy()

    # Group split by match so unseen demo matches are evaluated (avoids match-level leakage)
    outer_split = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_SEED)
    train_val_idx, test_idx = next(outer_split.split(X, y, groups=groups))

    X_tv, y_tv, g_tv = X.iloc[train_val_idx], y[train_val_idx], groups[train_val_idx]
    X_test, y_test = X.iloc[test_idx], y[test_idx]

    inner_split = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=RANDOM_SEED)
    train_idx, val_idx = next(inner_split.split(X_tv, y_tv, groups=g_tv))

    X_train, y_train = X_tv.iloc[train_idx], y_tv[train_idx]
    X_val, y_val = X_tv.iloc[val_idx], y_tv[val_idx]

    models: dict[str, Any] = {
        "RandomForestRegressor": RandomForestRegressor(
            n_estimators=250,
            max_depth=14,
            min_samples_leaf=2,
            random_state=RANDOM_SEED,
            n_jobs=-1,
        ),
    }

    xgboost_available = False
    try:
        from xgboost import XGBRegressor  # type: ignore

        models["XGBRegressor"] = XGBRegressor(
            n_estimators=250,
            max_depth=5,
            learning_rate=0.05,
            subsample=0.85,
            colsample_bytree=0.85,
            objective="reg:squarederror",
            random_state=RANDOM_SEED,
            n_jobs=-1,
        )
        xgboost_available = True
    except ImportError:
        pass

    fitted: dict[str, Pipeline] = {}
    val_metrics: dict[str, Any] = {}
    test_metrics: dict[str, Any] = {}

    for name, reg in models.items():
        pipe = Pipeline(steps=[
            ("prep", build_preprocessor()),
            ("reg", reg),
        ])
        pipe.fit(X_train, y_train)
        fitted[name] = pipe

        val_pred = np.clip(pipe.predict(X_val), 0.0, None)
        test_pred = np.clip(pipe.predict(X_test), 0.0, None)
        val_metrics[name] = evaluate_regression(y_val, val_pred)
        test_metrics[name] = evaluate_regression(y_test, test_pred)

    # Select best regressor by lowest validation RMSE, then lowest validation MAE
    best_model_name = min(
        val_metrics.keys(),
        key=lambda m: (val_metrics[m]["rmse"], val_metrics[m]["mae"]),
    )
    best_pipeline = fitted[best_model_name]
    feature_names = list(best_pipeline.named_steps["prep"].get_feature_names_out())

    est = best_pipeline.named_steps["reg"]
    importances = getattr(est, "feature_importances_", np.ones(len(feature_names)))
    top_features = [
        {"feature": feature_names[i], "importance": round(float(importances[i]), 5)}
        for i in np.argsort(importances)[::-1][:10]
    ]

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_pipeline, ARTIFACT_DIR / "best_demand_model_pipeline.joblib")

    metadata = {
        "project": "MIDAAN 2030",
        "phase": "Phase 4 - Ticket Demand Forecasting",
        "data_origin": "simulated_demo",
        "random_seed": RANDOM_SEED,
        "xgboost_available": xgboost_available,
        "split_strategy": "GroupShuffleSplit on demo_match_id (unseen demo matches in val/test)",
        "splits": {
            "train_rows": int(len(X_train)),
            "val_rows": int(len(X_val)),
            "test_rows": int(len(X_test)),
        },
        "target_variable": TARGET_COL,
        "excluded_columns": DROP_COLS,
        "feature_columns": feature_cols,
        "transformed_feature_names": feature_names,
        "best_model": best_model_name,
        "top_features": top_features,
    }
    (ARTIFACT_DIR / "feature_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    eval_payload = {
        "dataset_audit": audit,
        "validation_metrics": val_metrics,
        "test_metrics": test_metrics,
        "top_features": top_features,
    }
    (ARTIFACT_DIR / "evaluation_results.json").write_text(json.dumps(eval_payload, indent=2), encoding="utf-8")

    report_lines = [
        "# MIDAAN 2030 — Phase 4 Ticket Demand Forecasting Report",
        "",
        "## 1. Dataset & Scientific Caveat",
        f"- **Source file:** `{DATA_PATH}` (`data_origin: simulated_demo`).",
        "- **Attendance vs. Demand:** Historical attendance does not equal ticket demand; this dataset simulates demand curves for demonstration only and does not forecast official 2030 ticketing.",
        f"- **Rows / Columns:** {audit['rows']} / {audit['columns']} | **Duplicates:** {audit['duplicate_rows']}",
        "",
        "## 2. Grouped Split & Leakage Prevention",
        f"- Grouped by `{GROUP_COL}` (`seed={RANDOM_SEED}`) so rows from the same demo match do not leak across train/val/test.",
        f"- Splits: Train={len(X_train)}, Val={len(X_val)}, Test={len(X_test)}.",
        "",
        "## 3. Model Comparison (Test Set)",
        "| Model | MAE | RMSE | R² |",
        "|---|---:|---:|---:|",
    ]
    for m_name, metrics in test_metrics.items():
        report_lines.append(f"| {m_name} | {metrics['mae']} | {metrics['rmse']} | {metrics['r2']} |")

    report_lines.extend([
        "",
        f"## 4. Selected Best Model: `{best_model_name}`",
        "- Selected by lowest validation `RMSE` (tie-breaker: validation `MAE`).",
        "",
        "## 5. Limitations",
        "- Built on simulated demand trajectories (`648` rows across `24` demo matches) rather than live historical booking logs.",
    ])
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Completed Phase 4. Best model: {best_model_name}. Artifacts saved to {ARTIFACT_DIR}")


if __name__ == "__main__":
    main()
