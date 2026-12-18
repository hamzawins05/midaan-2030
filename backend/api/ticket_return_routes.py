from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend.api.deps import get_current_user, get_db
from backend.db.models import User
from backend.schemas.ticket_return import (
    TicketReturnListResponse,
    TicketReturnRequest,
    TicketReturnResponse,
)
from backend.services.return_service import (
    ReturnConfigurationError,
    ReturnConflictError,
    ReturnEligibilityError,
    ReturnForbiddenError,
    ReturnNotFoundError,
    get_authorized_return,
    get_return_for_ticket,
    list_accessible_returns,
    return_ticket_and_simulate_refund,
    serialize_return,
)

router = APIRouter(tags=["Ticket Returns & Simulated Refunds"])


def _map_return_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ReturnNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ReturnForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, ReturnConflictError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, ReturnEligibilityError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    if isinstance(exc, ReturnConfigurationError):
        return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Ticket return error.")


@router.post(
    "/api/v1/tickets/{ticket_id}/return",
    response_model=TicketReturnResponse,
    status_code=status.HTTP_201_CREATED,
)
def return_ticket_endpoint(
    ticket_id: int,
    payload: TicketReturnRequest | None = None,
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketReturnResponse:
    body = payload or TicketReturnRequest()
    effective_key = idempotency_header or body.idempotency_key
    try:
        refund = return_ticket_and_simulate_refund(
            db,
            current_user=current_user,
            ticket_id=ticket_id,
            reason=body.reason,
            idempotency_key=effective_key,
        )
    except Exception as exc:
        raise _map_return_error(exc) from exc
    return TicketReturnResponse(**serialize_return(db, refund))


@router.get(
    "/api/v1/tickets/{ticket_id}/return",
    response_model=TicketReturnResponse,
)
def get_ticket_return_endpoint(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketReturnResponse:
    try:
        refund = get_return_for_ticket(db, current_user=current_user, ticket_id=ticket_id)
    except Exception as exc:
        raise _map_return_error(exc) from exc
    return TicketReturnResponse(**serialize_return(db, refund))


@router.get(
    "/api/v1/returns",
    response_model=TicketReturnListResponse,
)
def list_returns_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketReturnListResponse:
    refunds = list_accessible_returns(db, current_user=current_user)
    items = [TicketReturnResponse(**serialize_return(db, r)) for r in refunds]
    return TicketReturnListResponse(items=items, total=len(items))


@router.get(
    "/api/v1/returns/{return_id}",
    response_model=TicketReturnResponse,
)
def get_return_endpoint(
    return_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TicketReturnResponse:
    try:
        refund = get_authorized_return(db, current_user=current_user, return_id=return_id)
    except Exception as exc:
        raise _map_return_error(exc) from exc
    return TicketReturnResponse(**serialize_return(db, refund))