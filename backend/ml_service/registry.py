from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

FRAUD_FEATURE_ORDER: list[str] = [
    "tx_count_1h",
    "tx_count_24h",
    "failed_payments_24h",
    "avg_seconds_between_tx",
    "account_age_days",
    "ticket_qty",
    "shared_signal_accounts",
    "category_tier",
    "is_high_demand_match",
]

DEMAND_FEATURE_ORDER: list[str] = [
    "host_city",
    "reported_net_capacity",
    "match_stage",
    "ticket_category",
    "price_usd_demo",
    "days_before_match",
    "is_weekend",
    "popularity_proxy",
]

DEFAULT_FRAUD_PIPELINE_PATH = Path("ml/artifacts/fraud/best_fraud_model_pipeline.joblib")
DEFAULT_FRAUD_META_PATH = Path("ml/artifacts/fraud/feature_metadata.json")
DEFAULT_DEMAND_PIPELINE_PATH = Path("ml/artifacts/demand/best_demand_model_pipeline.joblib")
DEFAULT_DEMAND_META_PATH = Path("ml/artifacts/demand/feature_metadata.json")


class ArtifactLoadError(RuntimeError):
    """Raised when a model artifact or metadata cannot be loaded."""


class ModelInferenceError(RuntimeError):
    """Raised when a loaded model produces invalid or non-finite output."""


@dataclass
class LoadedModelBundle:
    name: str
    pipeline: Any
    model_version: str
    data_origin: str
    allowed_categories: dict[str, set[str]]


def _extract_allowed_categories(pipeline: Any, feature_order: list[str]) -> dict[str, set[str]]:
    allowed: dict[str, set[str]] = {}
    prep = getattr(pipeline, "named_steps", {}).get("prep")
    if prep is None or not hasattr(prep, "transformers_"):
        return allowed

    for _, transformer, cols in prep.transformers_:
        if transformer == "drop":
            continue
        col_list = list(cols) if isinstance(cols, (list, tuple, pd.Index)) else [cols]
        ohe = getattr(transformer, "named_steps", {}).get("onehot") if hasattr(transformer, "named_steps") else None
        if ohe is not None and hasattr(ohe, "categories_"):
            for idx, col_name in enumerate(col_list):
                if col_name in feature_order and idx < len(ohe.categories_):
                    allowed[col_name] = {str(item) for item in ohe.categories_[idx]}
    return allowed


def _load_bundle(
    name: str,
    pipeline_path: Path,
    meta_path: Path,
    feature_order: list[str],
    default_version: str,
    default_origin: str,
) -> LoadedModelBundle:
    if not pipeline_path.exists():
        raise ArtifactLoadError(f"{name} model artifact not found at '{pipeline_path}'")

    try:
        pipeline = joblib.load(pipeline_path)
    except Exception as exc:
        raise ArtifactLoadError(f"Failed to load {name} model artifact") from exc

    version = default_version
    origin = default_origin
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            seed = meta.get("random_seed", "2030")
            best = meta.get("best_model", name)
            version = f"{best}-seed-{seed}"
            origin = str(meta.get("data_origin", default_origin))
        except Exception:
            pass

    allowed_cats = _extract_allowed_categories(pipeline, feature_order)
    return LoadedModelBundle(
        name=name,
        pipeline=pipeline,
        model_version=version,
        data_origin=origin,
        allowed_categories=allowed_cats,
    )


class MLModelRegistry:
    """Holds loaded inference pipelines once per application lifecycle without retraining."""

    def __init__(
        self,
        fraud_pipeline_path: Path = DEFAULT_FRAUD_PIPELINE_PATH,
        fraud_meta_path: Path = DEFAULT_FRAUD_META_PATH,
        demand_pipeline_path: Path = DEFAULT_DEMAND_PIPELINE_PATH,
        demand_meta_path: Path = DEFAULT_DEMAND_META_PATH,
    ) -> None:
        self.fraud_pipeline_path = fraud_pipeline_path
        self.fraud_meta_path = fraud_meta_path
        self.demand_pipeline_path = demand_pipeline_path
        self.demand_meta_path = demand_meta_path
        self.fraud_bundle: LoadedModelBundle | None = None
        self.demand_bundle: LoadedModelBundle | None = None
        self.fraud_error: str | None = None
        self.demand_error: str | None = None

    def load_all(self) -> None:
        try:
            self.fraud_bundle = _load_bundle(
                name="fraud",
                pipeline_path=self.fraud_pipeline_path,
                meta_path=self.fraud_meta_path,
                feature_order=FRAUD_FEATURE_ORDER,
                default_version="LogisticRegression-seed-2030",
                default_origin="synthetic_demo",
            )
            self.fraud_error = None
        except ArtifactLoadError as exc:
            self.fraud_bundle = None
            self.fraud_error = str(exc)

        try:
            self.demand_bundle = _load_bundle(
                name="demand",
                pipeline_path=self.demand_pipeline_path,
                meta_path=self.demand_meta_path,
                feature_order=DEMAND_FEATURE_ORDER,
                default_version="RandomForestRegressor-seed-2030",
                default_origin="simulated_demo",
            )
            self.demand_error = None
        except ArtifactLoadError as exc:
            self.demand_bundle = None
            self.demand_error = str(exc)


def validate_finite_float(value: float, label: str) -> float:
    fval = float(value)
    if math.isnan(fval) or math.isinf(fval):
        raise ModelInferenceError(f"Invalid non-finite output for {label}")
    return fval
