from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from backend.ml_service.demand_service import forecast_demand
from backend.ml_service.fraud_service import predict_fraud
from backend.ml_service.registry import MLModelRegistry, ModelInferenceError
from backend.ml_service.schemas import (
    DemandForecastRequest,
    DemandForecastResponse,
    FraudPredictRequest,
    FraudPredictResponse,
)

router = APIRouter(prefix="/api/v1/ai", tags=["AI Inference"])


def _get_registry(request: Request) -> MLModelRegistry:
    registry = getattr(request.app.state, "ml_registry", None)
    if registry is None:
        registry = MLModelRegistry()
        registry.load_all()
        request.app.state.ml_registry = registry
    return registry


@router.post("/fraud/predict", response_model=FraudPredictResponse, status_code=status.HTTP_200_OK)
def fraud_predict_endpoint(payload: FraudPredictRequest, request: Request) -> FraudPredictResponse:
    registry = _get_registry(request)
    if registry.fraud_bundle is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fraud detection model is currently unavailable.",
        )
    try:
        return predict_fraud(registry.fraud_bundle, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ModelInferenceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.post("/demand/forecast", response_model=DemandForecastResponse, status_code=status.HTTP_200_OK)
def demand_forecast_endpoint(payload: DemandForecastRequest, request: Request) -> DemandForecastResponse:
    registry = _get_registry(request)
    if registry.demand_bundle is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demand forecasting model is currently unavailable.",
        )
    try:
        return forecast_demand(registry.demand_bundle, payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ModelInferenceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
