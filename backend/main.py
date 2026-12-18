from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from backend.api.admission_routes import router as admission_router
from backend.api.attendee_routes import router as attendee_router
from backend.api.auth_routes import router as auth_router
from backend.api.catalog_routes import router as catalog_router
from backend.api.ml_routes import router as ml_router
from backend.api.payment_routes import router as payment_router
from backend.api.reservation_routes import router as reservation_router
from backend.api.ticket_routes import router as ticket_router
from backend.api.ticket_return_routes import router as ticket_return_router
from backend.ml_service.registry import MLModelRegistry

REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_HTML_PATH = REPO_ROOT / "frontend" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    registry = MLModelRegistry()
    registry.load_all()
    app.state.ml_registry = registry
    yield


app = FastAPI(title="MIDAAN 2030 API", version="1.6.0", lifespan=lifespan)
app.include_router(auth_router)
app.include_router(catalog_router)
app.include_router(attendee_router)
app.include_router(reservation_router)
app.include_router(payment_router)
app.include_router(ticket_router)
app.include_router(ticket_return_router)
app.include_router(admission_router)
app.include_router(ml_router)


def _get_registry() -> MLModelRegistry:
    registry = getattr(app.state, "ml_registry", None)
    if not isinstance(registry, MLModelRegistry):
        registry = MLModelRegistry()
        registry.load_all()
        app.state.ml_registry = registry
    return registry


@app.get("/", response_class=HTMLResponse)
def root() -> HTMLResponse:
    if not FRONTEND_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="Frontend entry page not found.")
    return HTMLResponse(content=FRONTEND_HTML_PATH.read_text(encoding="utf-8"))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/ai/status")
def ai_status() -> dict[str, Any]:
    registry = _get_registry()
    return {
        "fraud_loaded": registry.fraud_bundle is not None,
        "demand_loaded": registry.demand_bundle is not None,
        "fraud_model_version": (
            registry.fraud_bundle.model_version if registry.fraud_bundle is not None else None
        ),
        "demand_model_version": (
            registry.demand_bundle.model_version if registry.demand_bundle is not None else None
        ),
    }