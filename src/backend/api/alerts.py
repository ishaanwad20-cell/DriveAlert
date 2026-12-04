"""Alert query and fleet-manager acknowledge/resolve endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_alert_service,
    get_backend_config,
    get_db,
    require_manager_authorization,
)
from src.backend.schemas import (
    AcknowledgementStatus,
    AlertActionRequest,
    AlertLevel,
    AlertResponse,
    PaginatedResponse,
)
from src.backend.services import AlertService


router = APIRouter(prefix="/api/alerts", tags=["Alerts"])


@router.get(
    "",
    response_model=PaginatedResponse[AlertResponse],
    summary="List fleet fatigue and system alerts",
)
def list_alerts(
    request: Request,
    acknowledgement_status: Optional[AcknowledgementStatus] = Query(default=None),
    level: Optional[AlertLevel] = Query(default=None),
    driver_id: Optional[str] = Query(default=None),
    device_id: Optional[str] = Query(default=None),
    session_id: Optional[str] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: AlertService = Depends(get_alert_service),
) -> PaginatedResponse[AlertResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_alerts(
        db,
        acknowledgement_status=(
            acknowledgement_status.value if acknowledgement_status else None
        ),
        level=level.value if level else None,
        driver_id=driver_id,
        device_id=device_id,
        session_id=session_id,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[AlertResponse](
        items=[AlertResponse.model_validate(item) for item in items],
        total=total,
        limit=resolved_limit,
        offset=offset,
    )


@router.get(
    "/{alert_id}",
    response_model=AlertResponse,
    summary="Get an alert record by ID",
)
def get_alert(
    alert_id: str,
    db: Session = Depends(get_db),
    service: AlertService = Depends(get_alert_service),
) -> AlertResponse:
    alert = service.get_alert(db, alert_id)
    return AlertResponse.model_validate(alert)


@router.post(
    "/{alert_id}/acknowledge",
    response_model=AlertResponse,
    summary="Acknowledge an active alert (manager authorization required)",
)
def acknowledge_alert(
    alert_id: str,
    payload: AlertActionRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: AlertService = Depends(get_alert_service),
) -> AlertResponse:
    alert = service.acknowledge_alert(db, alert_id, payload)
    return AlertResponse.model_validate(alert)


@router.post(
    "/{alert_id}/resolve",
    response_model=AlertResponse,
    summary="Resolve an alert (manager authorization required)",
)
def resolve_alert(
    alert_id: str,
    payload: AlertActionRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: AlertService = Depends(get_alert_service),
) -> AlertResponse:
    alert = service.resolve_alert(db, alert_id, payload)
    return AlertResponse.model_validate(alert)
