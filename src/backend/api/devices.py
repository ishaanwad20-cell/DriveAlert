"""Device registration, heartbeat, and driver assignment endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from src.backend.dependencies import get_backend_config, get_db, get_device_service
from src.backend.schemas import (
    ConnectionStatus,
    DeviceAssignRequest,
    DeviceHeartbeatRequest,
    DeviceRegisterRequest,
    DeviceResponse,
    PaginatedResponse,
)
from src.backend.services import DeviceService


router = APIRouter(prefix="/api/devices", tags=["Devices"])


@router.get(
    "",
    response_model=PaginatedResponse[DeviceResponse],
    summary="List registered monitoring devices",
)
def list_devices(
    request: Request,
    connection_status: Optional[ConnectionStatus] = Query(default=None),
    limit: Optional[int] = Query(default=None, ge=1),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: DeviceService = Depends(get_device_service),
) -> PaginatedResponse[DeviceResponse]:
    cfg = get_backend_config(request).monitoring
    resolved_limit = min(limit or cfg.default_page_size, cfg.max_page_size)
    items, total = service.list_devices(
        db,
        connection_status=connection_status.value if connection_status else None,
        limit=resolved_limit,
        offset=offset,
    )
    return PaginatedResponse[DeviceResponse](
        items=[DeviceResponse.model_validate(item) for item in items],
        total=total,
        limit=resolved_limit,
        offset=offset,
    )


@router.post(
    "/register",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register or refresh a monitoring device",
)
def register_device(
    payload: DeviceRegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
    service: DeviceService = Depends(get_device_service),
) -> DeviceResponse:
    device, created = service.register_device(db, payload)
    response.status_code = (
        status.HTTP_201_CREATED if created else status.HTTP_200_OK
    )
    return DeviceResponse.model_validate(device)


@router.get(
    "/{device_id}",
    response_model=DeviceResponse,
    summary="Get a monitoring device by ID",
)
def get_device(
    device_id: str,
    db: Session = Depends(get_db),
    service: DeviceService = Depends(get_device_service),
) -> DeviceResponse:
    device = service.get_device(db, device_id)
    return DeviceResponse.model_validate(device)


@router.post(
    "/{device_id}/heartbeat",
    response_model=DeviceResponse,
    summary="Record device heartbeat and health state",
)
def device_heartbeat(
    device_id: str,
    payload: DeviceHeartbeatRequest,
    db: Session = Depends(get_db),
    service: DeviceService = Depends(get_device_service),
) -> DeviceResponse:
    device = service.record_heartbeat(db, device_id, payload)
    return DeviceResponse.model_validate(device)


@router.patch(
    "/{device_id}/assignment",
    response_model=DeviceResponse,
    summary="Assign or unassign a driver to a device",
)
def assign_device_driver(
    device_id: str,
    payload: DeviceAssignRequest,
    db: Session = Depends(get_db),
    service: DeviceService = Depends(get_device_service),
) -> DeviceResponse:
    device = service.assign_driver(db, device_id, payload.driver_id)
    return DeviceResponse.model_validate(device)
