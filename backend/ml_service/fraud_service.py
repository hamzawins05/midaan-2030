from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from backend.ml_service.registry import (
    FRAUD_FEATURE_ORDER,
    LoadedModelBundle,
    ModelInferenceError,
    validate_finite_float,
)
from backend.ml_service.schemas import FraudPredictRequest, FraudPredictResponse, RiskIndicator

HUMAN_REVIEW_ADVICE = (
    "Flag for administrative human review only. Do not automatically ban, block, or penalize the user."
)


def _risk_category(prob: float) -> str:
    if prob >= 0.70:
        return "High"
    if prob >= 0.35:
        return "Medium"
    return "Low"


def _extract_linear_indicators(pipeline: Any, row_df: pd.DataFrame) -> list[RiskIndicator]:
    prep = getattr(pipeline, "named_steps", {}).get("prep")
    clf = getattr(pipeline, "named_steps", {}).get("clf")
    if prep is None or clf is None or not hasattr(clf, "coef_"):
        return []

    try:
        X_trans = prep.transform(row_df)
        feat_names = list(prep.get_feature_names_out())
        coefs = np.asarray(clf.coef_).ravel()
        vals = np.asarray(X_trans).ravel()
        if len(feat_names) != len(coefs) or len(vals) != len(coefs):
            return []

        contribs = vals * coefs
        order = np.argsort(np.abs(contribs))[::-1][:5]
        indicators: list[RiskIndicator] = []
        for idx in order:
            c_val = float(contribs[idx])
            t_val = float(vals[idx])
            if np.isnan(c_val) or np.isinf(c_val) or np.isnan(t_val) or np.isinf(t_val):
                continue
            indicators.append(
                RiskIndicator(
                    feature=str(feat_names[idx]),
                    transformed_value=round(t_val, 4),
                    contribution=round(c_val, 4),
                    direction="increases_risk" if c_val >= 0 else "decreases_risk",
                )
            )
        return indicators
    except Exception:
        return []


def predict_fraud(bundle: LoadedModelBundle, payload: FraudPredictRequest) -> FraudPredictResponse:
    if "category_tier" in bundle.allowed_categories:
        allowed = bundle.allowed_categories["category_tier"]
        if allowed and payload.category_tier not in allowed:
            raise ValueError(f"Unsupported category_tier '{payload.category_tier}'")

    ordered_row = {col: getattr(payload, col) for col in FRAUD_FEATURE_ORDER}
    row_df = pd.DataFrame([ordered_row], columns=FRAUD_FEATURE_ORDER)

    try:
        probs = bundle.pipeline.predict_proba(row_df)
        prob_suspicious = validate_finite_float(float(probs[0, 1]), "suspicious_probability")
    except ModelInferenceError:
        raise
    except Exception as exc:
        raise ModelInferenceError("Fraud model prediction failed") from exc

    if not (0.0 <= prob_suspicious <= 1.0):
        raise ModelInferenceError("Predicted probability outside [0.0, 1.0]")

    pred_class = 1 if prob_suspicious >= 0.5 else 0
    indicators = _extract_linear_indicators(bundle.pipeline, row_df)

    return FraudPredictResponse(
        predicted_class=pred_class,
        suspicious_probability=round(prob_suspicious, 6),
        risk_category=_risk_category(prob_suspicious),  # type: ignore[arg-type]
        model_version=bundle.model_version,
        data_origin=bundle.data_origin,
        human_review_recommendation=HUMAN_REVIEW_ADVICE,
        risk_indicators=indicators,
    )
