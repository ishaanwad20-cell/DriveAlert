"""Shift management, attendance check-in/out, and shift coverage REST endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_backend_config,
    get_db,
    get_shift_service,
    require_manager_authorization,
)
from src.backend.schemas import (
    PaginatedResponse,
    ScheduledShiftStatus,
    ShiftAnalyticsSummary,
    ShiftAssignDriverRequest,
    ShiftCheckActionRequest,
    ShiftCreate,
    ShiftResponse,
    ShiftUpdate,
)
from src.backend.services.shift_service import ShiftService


router = APIRouter(prefix="/api/shifts", tags=["Shifts"])


@router.get(
    "/analytics/summary",
    response_model=ShiftAnalyticsSummary,
    summary="Retrieve shift coverage, utilization, missed check-in, and break summary",
)
def get_shift_analytics_summary(
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftAnalyticsSummary:
    return service.get_analytics_summary(db)


@router.get(
    "/drivers/{driver_id}/history",
    response_model=PaginatedResponse[ShiftResponse],
    summary="Get scheduled and completed shift history for a driver",
)
def get_driver_shift_history(
    request: Request,
    driver_id: str,
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> PaginatedResponse[ShiftResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_shifts(
        db, driver_id=driver_id, limit=resolved_limit, offset=offset
    )
    return PaginatedResponse[ShiftResponse](
        items=items, total=total, limit=resolved_limit, offset=offset
    )


@router.get(
    "",
    response_model=PaginatedResponse[ShiftResponse],
    summary="List fleet shifts with optional status, driver, and time-window filters",
)
def list_shifts(
    request: Request,
    status_filter: Optional[ScheduledShiftStatus] = Query(default=None, alias="status"),
    driver_id: Optional[str] = Query(default=None),
    from_time: Optional[datetime] = Query(default=None),
    to_time: Optional[datetime] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> PaginatedResponse[ShiftResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_shifts(
        db,
        status=status_filter.value if status_filter else None,
        driver_id=driver_id,
        from_time=from_time,
        to_time=to_time,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[ShiftResponse](
        items=items, total=total, limit=resolved_limit, offset=offset
    )


@router.post(
    "",
    response_model=ShiftResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a shift with optional break schedule and initial driver assignments",
)
def create_shift(
    payload: ShiftCreate,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.create_shift(db, payload)


@router.get(
    "/{shift_id}",
    response_model=ShiftResponse,
    summary="Get full shift details, break schedule, and driver attendance",
)
def get_shift(
    shift_id: str,
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    shift = service.get_shift(db, shift_id)
    return service.serialize_shift(db, shift)


@router.patch(
    "/{shift_id}",
    response_model=ShiftResponse,
    summary="Update shift details, status, times, or break schedule",
)
def update_shift(
    shift_id: str,
    payload: ShiftUpdate,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.update_shift(db, shift_id, payload)


@router.post(
    "/{shift_id}/assignments",
    response_model=ShiftResponse,
    summary="Assign a driver to a shift with overlap conflict detection",
)
def assign_driver_to_shift(
    shift_id: str,
    payload: ShiftAssignDriverRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.assign_driver(db, shift_id, payload)


@router.delete(
    "/{shift_id}/assignments/{driver_id}",
    response_model=ShiftResponse,
    summary="Unassign a driver from a shift",
)
def unassign_driver_from_shift(
    shift_id: str,
    driver_id: str,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.unassign_driver(db, shift_id, driver_id)


@router.post(
    "/{shift_id}/check-in",
    response_model=ShiftResponse,
    summary="Record actual driver check-in timestamp for a shift",
)
def check_in_driver(
    shift_id: str,
    payload: ShiftCheckActionRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.check_in(db, shift_id, payload)


@router.post(
    "/{shift_id}/check-out",
    response_model=ShiftResponse,
    summary="Record actual driver check-out timestamp for a shift",
)
def check_out_driver(
    shift_id: str,
    payload: ShiftCheckActionRequest,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: ShiftService = Depends(get_shift_service),
) -> ShiftResponse:
    return service.check_out(db, shift_id, payload)
