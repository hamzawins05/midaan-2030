from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from backend.api.ml_routes import router as ml_router
from backend.ml_service.registry import (
    DEMAND_FEATURE_ORDER,
    FRAUD_FEATURE_ORDER,
    MLModelRegistry,
)


def _build_dummy_fraud_pipeline() -> Pipeline:
    rows = []
    y = []
    tiers = ["Standard", "Premium", "VIP"]
    for i in range(120):
        susp = int(i % 4 == 0)
        rows.append({
            "tx_count_1h": 10 if susp else 1,
            "tx_count_24h": 18 if susp else 2,
            "failed_payments_24h": 5 if susp else 0,
            "avg_seconds_between_tx": 6.0 if susp else 900.0,
            "account_age_days": 2 if susp else 180,
            "ticket_qty": 6 if susp else 2,
            "shared_signal_accounts": 7 if susp else 1,
            "category_tier": tiers[i % 3],
            "is_high_demand_match": 1 if susp else 0,
        })
        y.append(susp)

    df = pd.DataFrame(rows)[FRAUD_FEATURE_ORDER]
    num_cols = [c for c in FRAUD_FEATURE_ORDER if c != "category_tier"]
    prep = ColumnTransformer([
        ("num", StandardScaler(), num_cols),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["category_tier"]),
    ])
    pipe = Pipeline([("prep", prep), ("clf", LogisticRegression(max_iter=500, random_state=42))])
    pipe.fit(df, np.array(y))
    return pipe


def _build_dummy_demand_pipeline() -> Pipeline:
    rows = []
    targets = []
    for i in range(60):
        cap = 42800.0 if i % 2 == 0 else 108800.0
        rows.append({
            "host_city": "Marrakech" if i % 2 == 0 else "Casablanca",
            "reported_net_capacity": cap,
            "match_stage": "Group",
            "ticket_category": "Standard",
            "price_usd_demo": 110.0,
            "days_before_match": 10 + (i % 30),
            "is_weekend": i % 2,
            "popularity_proxy": 0.85,
        })
        targets.append(cap * 1.4 if i % 3 == 0 else cap * 0.4)

    df = pd.DataFrame(rows)[DEMAND_FEATURE_ORDER]
    num_cols = ["reported_net_capacity", "price_usd_demo", "days_before_match", "is_weekend", "popularity_proxy"]
    cat_cols = ["host_city", "match_stage", "ticket_category"]
    prep = ColumnTransformer([
        ("num", StandardScaler(), num_cols),
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat_cols),
    ])
    pipe = Pipeline([("prep", prep), ("reg", RandomForestRegressor(n_estimators=20, random_state=42))])
    pipe.fit(df, np.array(targets))
    return pipe


def _make_app(registry: MLModelRegistry) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        registry.load_all()
        app.state.ml_registry = registry
        yield

    app = FastAPI(lifespan=lifespan)
    app.include_router(ml_router)
    return app


def test_fraud_prediction_success_and_human_review_only(tmp_path: Path) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        resp = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 12,
                "tx_count_24h": 20,
                "failed_payments_24h": 6,
                "avg_seconds_between_tx": 5.0,
                "account_age_days": 1,
                "ticket_qty": 8,
                "shared_signal_accounts": 9,
                "category_tier": "VIP",
                "is_high_demand_match": 1,
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["predicted_class"] in (0, 1)
    assert 0.0 <= body["suspicious_probability"] <= 1.0
    assert body["risk_category"] in ("Low", "Medium", "High")
    rec = body["human_review_recommendation"].lower()
    assert "human review" in rec
    assert "do not automatically ban" in rec


def test_demand_forecast_success_and_uncapped_potential_demand(tmp_path: Path) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        resp = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Casablanca",
                "reported_net_capacity": 108800.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": 110.0,
                "days_before_match": 10,
                "is_weekend": 1,
                "popularity_proxy": 0.95,
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["predicted_potential_demand"] >= 0.0
    assert body["reported_stadium_capacity"] == 108800.0
    assert body["data_origin"] == "simulated_demo"
    assert "synthetic" in body["synthetic_data_disclaimer"].lower()
    if body["predicted_potential_demand"] > body["reported_stadium_capacity"]:
        assert body["estimated_unmet_demand"] > 0.0
        assert body["capacity_pressure_ratio"] > 1.0


def test_demand_zero_capacity_safe(tmp_path: Path) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        resp = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Marrakech",
                "reported_net_capacity": 0.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": 110.0,
                "days_before_match": 15,
                "is_weekend": 0,
                "popularity_proxy": 0.5,
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["capacity_pressure_ratio"] is None
    assert body["estimated_unmet_demand"] is None


def test_missing_and_unexpected_fields_rejected(tmp_path: Path) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        r_missing = client.post("/api/v1/ai/fraud/predict", json={"tx_count_1h": 1})
        assert r_missing.status_code == 422

        r_extra = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Casablanca",
                "reported_net_capacity": 108800.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": 110.0,
                "days_before_match": 10,
                "is_weekend": 1,
                "popularity_proxy": 0.8,
                "unexpected_col": 123,
            },
        )
        assert r_extra.status_code == 422


def test_invalid_numeric_and_category_values_rejected(tmp_path: Path) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        r_bad_cat = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 1,
                "tx_count_24h": 2,
                "failed_payments_24h": 0,
                "avg_seconds_between_tx": 120.0,
                "account_age_days": 30,
                "ticket_qty": 2,
                "shared_signal_accounts": 1,
                "category_tier": "UltraVIP",
                "is_high_demand_match": 0,
            },
        )
        assert r_bad_cat.status_code == 422

        r_bad_num = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Casablanca",
                "reported_net_capacity": 108800.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": -5.0,
                "days_before_match": 10,
                "is_weekend": 1,
                "popularity_proxy": 1.5,
            },
        )
        assert r_bad_num.status_code == 422


def test_model_loading_failure_and_unavailable_handling(tmp_path: Path) -> None:
    reg = MLModelRegistry(
        fraud_pipeline_path=tmp_path / "missing_fraud.joblib",
        demand_pipeline_path=tmp_path / "missing_demand.joblib",
    )
    with TestClient(_make_app(reg)) as client:
        assert reg.fraud_bundle is None
        assert reg.demand_bundle is None
        r1 = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 1,
                "tx_count_24h": 2,
                "failed_payments_24h": 0,
                "avg_seconds_between_tx": 120.0,
                "account_age_days": 30,
                "ticket_qty": 2,
                "shared_signal_accounts": 1,
                "category_tier": "Standard",
                "is_high_demand_match": 0,
            },
        )
        r2 = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Casablanca",
                "reported_net_capacity": 108800.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": 110.0,
                "days_before_match": 10,
                "is_weekend": 1,
                "popularity_proxy": 0.5,
            },
        )
    assert r1.status_code == 503
    assert r2.status_code == 503


def test_no_retraining_and_invalid_output_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fraud_path = tmp_path / "fraud.joblib"
    demand_path = tmp_path / "demand.joblib"
    joblib.dump(_build_dummy_fraud_pipeline(), fraud_path)
    joblib.dump(_build_dummy_demand_pipeline(), demand_path)

    def _forbidden_fit(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("fit() must never be called during inference")

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        assert reg.fraud_bundle is not None
        assert reg.demand_bundle is not None

        monkeypatch.setattr(reg.fraud_bundle.pipeline, "fit", _forbidden_fit)
        monkeypatch.setattr(reg.demand_bundle.pipeline, "fit", _forbidden_fit)

        ok_resp = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 1,
                "tx_count_24h": 2,
                "failed_payments_24h": 0,
                "avg_seconds_between_tx": 120.0,
                "account_age_days": 30,
                "ticket_qty": 2,
                "shared_signal_accounts": 1,
                "category_tier": "Standard",
                "is_high_demand_match": 0,
            },
        )
        assert ok_resp.status_code == 200

        monkeypatch.setattr(reg.fraud_bundle.pipeline, "predict_proba", lambda _df: np.array([[0.2, 1.5]]))
        r_bad_prob = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 1,
                "tx_count_24h": 2,
                "failed_payments_24h": 0,
                "avg_seconds_between_tx": 120.0,
                "account_age_days": 30,
                "ticket_qty": 2,
                "shared_signal_accounts": 1,
                "category_tier": "Standard",
                "is_high_demand_match": 0,
            },
        )
        assert r_bad_prob.status_code == 500

def test_real_saved_artifacts_end_to_end() -> None:
    fraud_path = Path("ml/artifacts/fraud/best_fraud_model_pipeline.joblib")
    demand_path = Path("ml/artifacts/demand/best_demand_model_pipeline.joblib")
    if not (fraud_path.exists() and demand_path.exists()):
        pytest.skip("Saved ML artifacts not present in workspace")

    reg = MLModelRegistry(fraud_pipeline_path=fraud_path, demand_pipeline_path=demand_path)
    with TestClient(_make_app(reg)) as client:
        assert reg.fraud_bundle is not None
        assert reg.demand_bundle is not None

        r_fraud = client.post(
            "/api/v1/ai/fraud/predict",
            json={
                "tx_count_1h": 1,
                "tx_count_24h": 2,
                "failed_payments_24h": 0,
                "avg_seconds_between_tx": 600.0,
                "account_age_days": 90,
                "ticket_qty": 2,
                "shared_signal_accounts": 1,
                "category_tier": "Standard",
                "is_high_demand_match": 0,
            },
        )
        assert r_fraud.status_code == 200
        assert 0.0 <= r_fraud.json()["suspicious_probability"] <= 1.0

        r_demand = client.post(
            "/api/v1/ai/demand/forecast",
            json={
                "host_city": "Casablanca",
                "reported_net_capacity": 108800.0,
                "match_stage": "Group",
                "ticket_category": "Standard",
                "price_usd_demo": 110.0,
                "days_before_match": 14,
                "is_weekend": 1,
                "popularity_proxy": 0.85,
            },
        )
        assert r_demand.status_code == 200
        assert r_demand.json()["predicted_potential_demand"] >= 0.0
