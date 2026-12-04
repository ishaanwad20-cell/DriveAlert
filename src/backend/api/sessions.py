"""Monitoring session lifecycle REST endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_backend_config,
    get_db,
    get_monitoring_service,
)
from src.backend.schemas import (
    PaginatedResponse,
    SessionEndRequest,
    SessionResponse,
    SessionStartRequest,
    SessionStatus,
)
from src.backend.services import MonitoringService


router = APIRouter(prefix="/api/sessions", tags=["Sessions"])


@router.post(
    "/start",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a new driver/device monitoring session",
)
def start_session(
    payload: SessionStartRequest,
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> SessionResponse:
    session = service.start_session(db, payload)
    return SessionResponse.model_validate(session)


@router.post(
    "/{session_id}/end",
    response_model=SessionResponse,
    summary="End an active monitoring session",
)
def end_session(
    session_id: str,
    payload: Optional[SessionEndRequest] = None,
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> SessionResponse:
    session = service.end_session(db, session_id, payload or SessionEndRequest())
    return SessionResponse.model_validate(session)


@router.get(
    "",
    response_model=PaginatedResponse[SessionResponse],
    summary="List monitoring sessions",
)
def list_sessions(
    request: Request,
    driver_id: Optional[str] = Query(default=None),
    device_id: Optional[str] = Query(default=None),
    session_status: Optional[SessionStatus] = Query(default=None, alias="status"),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> PaginatedResponse[SessionResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_sessions(
        db,
        driver_id=driver_id,
        device_id=device_id,
        status=session_status.value if session_status else None,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[SessionResponse](
        items=[SessionResponse.model_validate(item) for item in items],
        total=total,
        limit=resolved_limit,
        offset=offset,
    )


@router.get(
    "/{session_id}",
    response_model=SessionResponse,
    summary="Get a monitoring session by ID",
)
def get_session(
    session_id: str,
    db: Session = Depends(get_db),
    service: MonitoringService = Depends(get_monitoring_service),
) -> SessionResponse:
    session = service.get_session(db, session_id)
    return SessionResponse.model_validate(session)
