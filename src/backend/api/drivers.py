"""Driver management REST endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from src.backend.dependencies import get_backend_config, get_db, get_driver_service
from src.backend.schemas import (
    DriverCreate,
    DriverResponse,
    DriverUpdate,
    PaginatedResponse,
    ShiftStatus,
)
from src.backend.services import DriverService


router = APIRouter(prefix="/api/drivers", tags=["Drivers"])


@router.get(
    "",
    response_model=PaginatedResponse[DriverResponse],
    summary="List registered fleet drivers",
)
def list_drivers(
    request: Request,
    shift_status: Optional[ShiftStatus] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: DriverService = Depends(get_driver_service),
) -> PaginatedResponse[DriverResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_drivers(
        db,
        shift_status=shift_status.value if shift_status else None,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[DriverResponse](
        items=[DriverResponse.model_validate(item) for item in items],
        total=total,
        limit=resolved_limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=DriverResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new fleet driver",
)
def create_driver(
    payload: DriverCreate,
    db: Session = Depends(get_db),
    service: DriverService = Depends(get_driver_service),
) -> DriverResponse:
    driver = service.create_driver(db, payload)
    return DriverResponse.model_validate(driver)


@router.get(
    "/{driver_id}",
    response_model=DriverResponse,
    summary="Get a fleet driver by ID",
)
def get_driver(
    driver_id: str,
    db: Session = Depends(get_db),
    service: DriverService = Depends(get_driver_service),
) -> DriverResponse:
    driver = service.get_driver(db, driver_id)
    return DriverResponse.model_validate(driver)


@router.patch(
    "/{driver_id}",
    response_model=DriverResponse,
    summary="Update driver details or shift status",
)
def update_driver(
    driver_id: str,
    payload: DriverUpdate,
    db: Session = Depends(get_db),
    service: DriverService = Depends(get_driver_service),
) -> DriverResponse:
    driver = service.update_driver(db, driver_id, payload)
    return DriverResponse.model_validate(driver)
