"""Driver operational availability and profile management endpoints."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from src.backend.dependencies import (
    get_availability_service,
    get_db,
    require_manager_authorization,
)
from src.backend.schemas import (
    DriverAvailabilityResponse,
    DriverOperationalProfileUpdate,
)
from src.backend.services.availability_service import DriverAvailabilityService


router = APIRouter(prefix="/api/availability", tags=["Availability"])


@router.get(
    "",
    response_model=List[DriverAvailabilityResponse],
    summary="List transparent 6-layer operational availability for all fleet drivers",
)
def list_driver_availability(
    available_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    service: DriverAvailabilityService = Depends(get_availability_service),
) -> List[DriverAvailabilityResponse]:
    return service.list_availability(db, available_only=available_only)


@router.get(
    "/{driver_id}",
    response_model=DriverAvailabilityResponse,
    summary="Inspect 6-layer operational availability for a single driver",
)
def get_driver_availability(
    driver_id: str,
    db: Session = Depends(get_db),
    service: DriverAvailabilityService = Depends(get_availability_service),
) -> DriverAvailabilityResponse:
    return service.get_driver_availability(db, driver_id)


@router.patch(
    "/{driver_id}/profile",
    response_model=DriverAvailabilityResponse,
    summary="Update driver operational employment status or qualifications",
)
def update_driver_operational_profile(
    driver_id: str,
    payload: DriverOperationalProfileUpdate,
    _auth: str = Depends(require_manager_authorization),
    db: Session = Depends(get_db),
    service: DriverAvailabilityService = Depends(get_availability_service),
) -> DriverAvailabilityResponse:
    service.update_operational_profile(db, driver_id, payload)
    return service.get_driver_availability(db, driver_id)
