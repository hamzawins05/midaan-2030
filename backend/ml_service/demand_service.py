from __future__ import annotations

import pandas as pd

from backend.ml_service.registry import (
    DEMAND_FEATURE_ORDER,
    LoadedModelBundle,
    ModelInferenceError,
    validate_finite_float,
)
from backend.ml_service.schemas import DemandForecastRequest, DemandForecastResponse

SYNTHETIC_DISCLAIMER = (
    "Trained on synthetic/simulated demonstration data (simulated_demo). "
    "Does not represent official 2030 World Cup demand or real-world ticket sales."
)
DEMAND_TYPE_NOTE = (
    "Predicted potential demand estimates unconstrained demand interest and is distinct from "
    "confirmed ticket sales and remaining stadium inventory."
)


def forecast_demand(bundle: LoadedModelBundle, payload: DemandForecastRequest) -> DemandForecastResponse:
    for cat_col in ("host_city", "match_stage", "ticket_category"):
        if cat_col in bundle.allowed_categories:
            allowed = bundle.allowed_categories[cat_col]
            val = getattr(payload, cat_col)
            if allowed and val not in allowed:
                raise ValueError(f"Unsupported {cat_col} '{val}'")

    ordered_row = {col: getattr(payload, col) for col in DEMAND_FEATURE_ORDER}
    row_df = pd.DataFrame([ordered_row], columns=DEMAND_FEATURE_ORDER)

    try:
        raw_pred = bundle.pipeline.predict(row_df)
        raw_val = validate_finite_float(float(raw_pred[0]), "predicted_potential_demand")
    except ModelInferenceError:
        raise
    except Exception as exc:
        raise ModelInferenceError("Demand model prediction failed") from exc

    # Preserve potential demand without capping at stadium capacity; clamp negative noise only at 0.0
    potential_demand = max(0.0, raw_val)
    capacity = validate_finite_float(payload.reported_net_capacity, "reported_stadium_capacity")

    if capacity > 0.0:
        pressure_ratio: float | None = round(potential_demand / capacity, 4)
        unmet_demand: float | None = round(max(0.0, potential_demand - capacity), 2)
    else:
        pressure_ratio = None
        unmet_demand = None

    return DemandForecastResponse(
        predicted_potential_demand=round(potential_demand, 2),
        reported_stadium_capacity=round(capacity, 2),
        capacity_pressure_ratio=pressure_ratio,
        estimated_unmet_demand=unmet_demand,
        model_version=bundle.model_version,
        data_origin=bundle.data_origin,
        synthetic_data_disclaimer=SYNTHETIC_DISCLAIMER,
        demand_type_note=DEMAND_TYPE_NOTE,
    )
