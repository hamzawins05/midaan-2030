from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

RANDOM_SEED = 2030
DATA_PATH = Path("ml/datasets/synthetic/fraud_transactions_50k.csv")
ARTIFACT_DIR = Path("ml/artifacts/fraud")
REPORT_PATH = Path("ml/fraud/FRAUD_DETECTION_REPORT.md")

TARGET_COL = "is_suspicious"
DROP_COLS = ["tx_id", "data_origin"]
NUMERIC_COLS = [
    "tx_count_1h",
    "tx_count_24h",
    "failed_payments_24h",
    "avg_seconds_between_tx",
    "account_age_days",
    "ticket_qty",
    "shared_signal_accounts",
    "is_high_demand_match",
]
CATEGORICAL_COLS = ["category_tier"]


def inspect_dataset(df: pd.DataFrame) -> dict[str, Any]:
    missing = df.isna().sum().to_dict()
    dup_rows = int(df.duplicated().sum())
    dup_tx_id = int(df["tx_id"].duplicated().sum()) if "tx_id" in df.columns else 0
    class_counts = df[TARGET_COL].value_counts().to_dict()
    class_rates = df[TARGET_COL].value_counts(normalize=True).round(6).to_dict()

    num_df = df[NUMERIC_COLS + [TARGET_COL]].select_dtypes(include=[np.number])
    corr = num_df.corr(numeric_only=True)
    high_corr_pairs = []
    cols = list(corr.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            val = float(corr.iloc[i, j])
            if abs(val) >= 0.75:
                high_corr_pairs.append({"pair": [cols[i], cols[j]], "pearson_r": round(val, 4)})

    return {
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "dtypes": {k: str(v) for k, v in df.dtypes.items()},
        "missing_values": {k: int(v) for k, v in missing.items()},
        "duplicate_rows": dup_rows,
        "duplicate_tx_id": dup_tx_id,
        "class_counts": {str(k): int(v) for k, v in class_counts.items()},
        "class_proportions": {str(k): float(v) for k, v in class_rates.items()},
        "high_correlation_pairs_abs_ge_0_75": high_corr_pairs,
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


def evaluate_binary_scores(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> dict[str, Any]:
    y_pred = (y_prob >= threshold).astype(int)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = [int(x) for x in cm.ravel()]
    return {
        "threshold": threshold,
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def compute_explanations(
    best_model_name: str,
    best_pipeline: Pipeline,
    X_sample: pd.DataFrame,
    feature_names: list[str],
) -> dict[str, Any]:
    preprocessor: ColumnTransformer = best_pipeline.named_steps["prep"]
    estimator = best_pipeline.named_steps["clf"]
    X_trans = preprocessor.transform(X_sample)

    try:
        import shap  # type: ignore

        if best_model_name in ("RandomForest", "XGBoost"):
            explainer = shap.TreeExplainer(estimator)
            sv = explainer.shap_values(X_trans)
            # Handle binary/3D SHAP outputs across versions
            arr = np.asarray(sv)
            if arr.ndim == 3:
                arr = arr[:, :, 1]
            mean_abs = np.abs(arr).mean(axis=0)
            top_indices = np.argsort(mean_abs)[::-1]
            global_importance = [
                {"feature": feature_names[idx], "mean_abs_shap": round(float(mean_abs[idx]), 5)}
                for idx in top_indices[:10]
            ]
            # Sample local explanation for highest-risk row in sample
            probs = best_pipeline.predict_proba(X_sample)[:, 1]
            top_idx = int(np.argmax(probs))
            local_contribs = sorted(
                [
                    {
                        "feature": feature_names[j],
                        "shap_value": round(float(arr[top_idx, j]), 5),
                        "direction": "increases_suspicion" if arr[top_idx, j] > 0 else "decreases_suspicion",
                    }
                    for j in range(len(feature_names))
                ],
                key=lambda item: abs(item["shap_value"]),
                reverse=True,
            )[:5]
            return {
                "method": "shap.TreeExplainer",
                "global_top_features": global_importance,
                "sample_high_risk_explanation": {
                    "sample_index": top_idx,
                    "predicted_risk_probability": round(float(probs[top_idx]), 4),
                    "recommended_action": "Flag for administrative review",
                    "top_contributors": local_contribs,
                },
            }
    except Exception as exc:
        shap_err = str(exc)
    else:
        shap_err = "Not applicable for linear estimator"

    # Fallback: model-native linear coefficients or tree feature importances
    if hasattr(estimator, "coef_"):
        weights = np.abs(np.asarray(estimator.coef_).ravel())
    elif hasattr(estimator, "feature_importances_"):
        weights = np.asarray(estimator.feature_importances_).ravel()
    else:
        weights = np.ones(len(feature_names))

    order = np.argsort(weights)[::-1]
    return {
        "method": "model_feature_importance_fallback",
        "shap_note": shap_err,
        "global_top_features": [
            {"feature": feature_names[idx], "importance": round(float(weights[idx]), 5)}
            for idx in order[:10]
        ],
    }


def main() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(f"Missing dataset: {DATA_PATH}. Run generate_fraud_data.py first.")

    df = pd.read_csv(DATA_PATH)
    audit = inspect_dataset(df)

    feature_cols = [c for c in df.columns if c not in DROP_COLS + [TARGET_COL]]
    X = df[feature_cols].copy()
    y = df[TARGET_COL].astype(int).to_numpy()

    # Stratified 70% train / 15% val / 15% test split
    X_train, X_temp, y_train, y_temp = train_test_split(
        X, y, test_size=0.30, random_state=RANDOM_SEED, stratify=y
    )
    X_val, X_test, y_val, y_test = train_test_split(
        X_temp, y_temp, test_size=0.50, random_state=RANDOM_SEED, stratify=y_temp
    )

    neg_count = int((y_train == 0).sum())
    pos_count = max(1, int((y_train == 1).sum()))
    scale_pos_weight = neg_count / pos_count

    candidates: dict[str, Any] = {
        "LogisticRegression": LogisticRegression(
            max_iter=1000,
            class_weight="balanced",
            random_state=RANDOM_SEED,
        ),
        "RandomForest": RandomForestClassifier(
            n_estimators=200,
            max_depth=14,
            min_samples_leaf=5,
            class_weight="balanced",
            n_jobs=-1,
            random_state=RANDOM_SEED,
        ),
    }

    xgboost_available = False
    try:
        from xgboost import XGBClassifier  # type: ignore

        candidates["XGBoost"] = XGBClassifier(
            n_estimators=250,
            max_depth=6,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            scale_pos_weight=scale_pos_weight,
            eval_metric="logloss",
            random_state=RANDOM_SEED,
            n_jobs=-1,
        )
        xgboost_available = True
    except ImportError:
        pass

    fitted_pipelines: dict[str, Pipeline] = {}
    val_results: dict[str, Any] = {}
    test_results: dict[str, Any] = {}

    for name, clf in candidates.items():
        pipe = Pipeline(steps=[
            ("prep", build_preprocessor()),
            ("clf", clf),
        ])
        pipe.fit(X_train, y_train)
        fitted_pipelines[name] = pipe

        val_probs = pipe.predict_proba(X_val)[:, 1]
        test_probs = pipe.predict_proba(X_test)[:, 1]
        val_results[name] = evaluate_binary_scores(y_val, val_probs)
        test_results[name] = evaluate_binary_scores(y_test, test_probs)

    # Unsupervised IsolationForest anomaly reference (fit on train features)
    iso_pipe = Pipeline(steps=[
        ("prep", build_preprocessor()),
        ("iso", IsolationForest(
            n_estimators=150,
            contamination="auto",
            random_state=RANDOM_SEED,
            n_jobs=-1,
        )),
    ])
    iso_pipe.fit(X_train)
    # Invert decision_function so higher score = more anomalous
    iso_test_anomaly_score = -iso_pipe.decision_function(X_test)
    iso_test_pred = (iso_pipe.predict(X_test) == -1).astype(int)
    iso_cm = confusion_matrix(y_test, iso_test_pred, labels=[0, 1])
    tn, fp, fn, tp = [int(x) for x in iso_cm.ravel()]
    test_results["IsolationForest_AnomalyBaseline"] = {
        "threshold": "iso_predict==-1",
        "precision": round(float(precision_score(y_test, iso_test_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, iso_test_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, iso_test_pred, zero_division=0)), 4),
        "pr_auc": round(float(average_precision_score(y_test, iso_test_anomaly_score)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, iso_test_anomaly_score)), 4),
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "note": "Unsupervised anomaly score reference; not a supervised fraud classifier.",
    }

    # Select best supervised model by validation PR-AUC, then validation F1
    best_model_name = max(
        val_results.keys(),
        key=lambda m: (val_results[m]["pr_auc"], val_results[m]["f1"]),
    )
    best_pipeline = fitted_pipelines[best_model_name]
    feature_names = list(best_pipeline.named_steps["prep"].get_feature_names_out())

    explanations = compute_explanations(
        best_model_name=best_model_name,
        best_pipeline=best_pipeline,
        X_sample=X_test.head(500),
        feature_names=feature_names,
    )

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_pipeline, ARTIFACT_DIR / "best_fraud_model_pipeline.joblib")
    joblib.dump(best_pipeline.named_steps["prep"], ARTIFACT_DIR / "preprocessor.joblib")
    joblib.dump(iso_pipe, ARTIFACT_DIR / "isolation_forest_baseline.joblib")

    metadata = {
        "project": "MIDAAN 2030",
        "phase": "Phase 3 - Fraud & Bot Detection",
        "data_origin": "synthetic_demo",
        "random_seed": RANDOM_SEED,
        "xgboost_available": xgboost_available,
        "splits": {
            "train_rows": int(len(X_train)),
            "val_rows": int(len(X_val)),
            "test_rows": int(len(X_test)),
        },
        "target_variable": TARGET_COL,
        "excluded_columns": DROP_COLS,
        "feature_columns": feature_cols,
        "transformed_feature_names": feature_names,
        "human_review_policy": "High risk flags transactions for administrative review; never auto-ban users.",
        "best_model": best_model_name,
    }
    (ARTIFACT_DIR / "feature_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    eval_payload = {
        "dataset_audit": audit,
        "validation_metrics": val_results,
        "test_metrics": test_results,
        "explanations": explanations,
    }
    (ARTIFACT_DIR / "evaluation_results.json").write_text(json.dumps(eval_payload, indent=2), encoding="utf-8")

    report_lines = [
        "# MIDAAN 2030 — Phase 3 Fraud & Bot Detection Report",
        "",
        "## 1. Dataset & Data Origin",
        f"- **Source file:** `{DATA_PATH}` (`data_origin: synthetic_demo`).",
        "- **Important limitation:** Trained on synthetic data; performance does not represent real-world 2030 ticketing fraud.",
        f"- **Rows / Columns:** {audit['rows']} / {audit['columns']} | **Exact duplicates:** {audit['duplicate_rows']} | **Duplicate tx_id:** {audit['duplicate_tx_id']}",
        f"- **Target (`{TARGET_COL}`) counts:** {audit['class_counts']} | **Proportions:** {audit['class_proportions']}",
        "",
        "## 2. Leakage Prevention & Split Strategy",
        f"- Excluded `{DROP_COLS}` from features; fit all preprocessing inside a `Pipeline` strictly on the training split.",
        f"- Stratified split (`seed={RANDOM_SEED}`): Train={len(X_train)}, Val={len(X_val)}, Test={len(X_test)}.",
        "",
        "## 3. Model Comparison (Test Set)",
        "| Model | Precision | Recall | F1 | PR-AUC | ROC-AUC | Confusion Matrix (TN, FP, FN, TP) |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for m_name, metrics in test_results.items():
        cm = metrics["confusion_matrix"]
        report_lines.append(
            f"| {m_name} | {metrics['precision']} | {metrics['recall']} | {metrics['f1']} | "
            f"{metrics['pr_auc']} | {metrics['roc_auc']} | ({cm['tn']}, {cm['fp']}, {cm['fn']}, {cm['tp']}) |"
        )

    report_lines.extend([
        "",
        f"## 4. Selected Best Model: `{best_model_name}`",
        "- Selected by validation `PR-AUC` (and `F1`), avoiding accuracy-only selection under class imbalance.",
        "- **Governance rule:** High-risk predictions recommend **\"Flag for administrative review\"** and never auto-ban accounts.",
        "",
        "## 5. Explainability & Limitations",
        f"- **Method:** `{explanations.get('method')}`",
        "- **Key limitations:** Synthetic generation assumptions, potential behavioral drift in live traffic, and avoiding IP/device-only fraud verdicts.",
    ])
    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")
    print(f"Completed Phase 3. Best model: {best_model_name}. Artifacts saved to {ARTIFACT_DIR}")


if __name__ == "__main__":
    main()
