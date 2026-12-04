"""Monitoring telemetry event ingestion and query endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_backend_config,
    get_db,
    get_monitoring_service,
)
from src.backend.schemas import (
    AlertLevel,
    AlertResponse,
    MonitoringEventIngestRequest,
    MonitoringEventIngestResponse,
    MonitoringEventResponse,
    PaginatedResponse,
)
from src.backend.services import MonitoringService


router = APIRouter(prefix="/api/monitoring", tags=["Monitoring"])


@router.post(
    "/events",
    response_model=MonitoringEventIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a Module 7 DecisionEvent idempotently",
)
def ingest_monitoring_event(
    payload: MonitoringEventIngestRequest,
    response: Response,
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringEventIngestResponse:
    event, alert, deduplicated = service.ingest_event(db, payload)
    response.status_code = (
        status.HTTP_200_OK if deduplicated else status.HTTP_201_CREATED
    )
    return MonitoringEventIngestResponse(
        deduplicated=deduplicated,
        event=MonitoringEventResponse.model_validate(event),
        alert=AlertResponse.model_validate(alert) if alert is not None else None,
    )


@router.get(
    "/events",
    response_model=PaginatedResponse[MonitoringEventResponse],
    summary="List paginated monitoring events",
)
def list_monitoring_events(
    request: Request,
    driver_id: Optional[str] = Query(default=None),
    device_id: Optional[str] = Query(default=None),
    session_id: Optional[str] = Query(default=None),
    alert_level: Optional[AlertLevel] = Query(default=None),
    decision_state: Optional[str] = Query(default=None),
    since: Optional[datetime] = Query(default=None),
    until: Optional[datetime] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> PaginatedResponse[MonitoringEventResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_events(
        db,
        driver_id=driver_id,
        device_id=device_id,
        session_id=session_id,
        alert_level=alert_level.value if alert_level else None,
        decision_state=decision_state,
        since=since,
        until=until,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[MonitoringEventResponse](
        items=[MonitoringEventResponse.model_validate(item) for item in items],
        total=total,
        limit=resolved_limit,
        offset=offset,
    )


@router.get(
    "/events/{event_id}",
    response_model=MonitoringEventResponse,
    summary="Get a monitoring event by event_id",
)
def get_monitoring_event(
    event_id: str,
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringEventResponse:
    event = service.get_event(db, event_id)
    return MonitoringEventResponse.model_validate(event)
