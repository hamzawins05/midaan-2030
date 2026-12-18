from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import User
from backend.schemas.admission import AdmissionValidateRequest, AdmissionValidateResponse
from backend.services.admission_service import (
    AdmissionForbiddenError,
    AdmissionPersistenceError,
    validate_and_admit_ticket,
)
from backend.services.ticket_service import TicketConfigurationError

router = APIRouter(tags=["Admissions & QR Validation"])


@router.post("/api/v1/admissions/validate", response_model=AdmissionValidateResponse)
def validate_admission_endpoint(
    payload: AdmissionValidateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AdmissionValidateResponse:
    try:
        result = validate_and_admit_ticket(
            db,
            scanner_user=current_user,
            qr_credential=payload.qr_credential,
            match_id=payload.match_id,
            gate_code=payload.gate_code,
        )
    except AdmissionForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except TicketConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except AdmissionPersistenceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    return AdmissionValidateResponse(**result)