"""FastAPI dependency providers and manager authorization checks."""

from __future__ import annotations

import hmac
import os
from typing import Generator, Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from src.backend.config import BackendConfig
from src.backend.database import session_scope
from src.backend.services import (
    AlertService,
    DeviceService,
    DispatchService,
    DriverAvailabilityService,
    DriverService,
    FleetWebSocketManager,
    MonitoringService,
    ShiftService,
)


def get_backend_config(request: Request) -> BackendConfig:
    """Retrieve application configuration from FastAPI state."""
    return request.app.state.config


def get_ws_manager(request: Request) -> FleetWebSocketManager:
    """Retrieve the shared ``FleetWebSocketManager`` instance."""
    return request.app.state.ws_manager


def get_db(request: Request) -> Generator[Session, None, None]:
    """Provide a request-scoped SQLAlchemy session."""
    factory = request.app.state.session_factory
    yield from session_scope(factory)


def get_driver_service(
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> DriverService:
    return DriverService(ws_manager=ws_manager)


def get_device_service(
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> DeviceService:
    return DeviceService(ws_manager=ws_manager)


def get_monitoring_service(
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> MonitoringService:
    return MonitoringService(ws_manager=ws_manager)


def get_alert_service(
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> AlertService:
    return AlertService(ws_manager=ws_manager)


def get_shift_service(
    config: BackendConfig = Depends(get_backend_config),
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> ShiftService:
    return ShiftService(ws_manager=ws_manager, policy=config.dispatch_policy)


def get_availability_service(
    config: BackendConfig = Depends(get_backend_config),
) -> DriverAvailabilityService:
    return DriverAvailabilityService(policy=config.dispatch_policy)


def get_dispatch_service(
    config: BackendConfig = Depends(get_backend_config),
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> DispatchService:
    avail = DriverAvailabilityService(policy=config.dispatch_policy)
    return DispatchService(
        ws_manager=ws_manager,
        policy=config.dispatch_policy,
        availability_service=avail,
    )


def require_manager_authorization(
    config: BackendConfig = Depends(get_backend_config),
    authorization: Optional[str] = Header(default=None),
    x_manager_token: Optional[str] = Header(default=None),
    x_client_role: Optional[str] = Header(default=None),
) -> str:
    """Enforce manager-only authorization for alert acknowledge/resolve actions.

    Explicitly blocks untrusted ``device`` callers (``403 Forbidden``). When
    ``DRIVEALERT_MANAGER_TOKEN`` (or the configured env var) is set, a matching
    Bearer token or ``X-Manager-Token`` header is required. Otherwise, callers
    must explicitly declare ``X-Client-Role: manager``.
    """
    role = (x_client_role or "").strip().lower()
    if role == "device":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Monitoring devices are not authorized to acknowledge or resolve alerts",
        )

    expected_token = os.environ.get(config.server.manager_token_env_var, "").strip()
    if expected_token:
        bearer_token = ""
        if authorization and authorization.lower().startswith("bearer "):
            bearer_token = authorization[7:].strip()
        provided = bearer_token or (x_manager_token or "").strip()
        if not provided or not hmac.compare_digest(provided, expected_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Valid fleet manager token is required",
            )
        return "manager_token"

    if role != "manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager authorization required (set X-Client-Role: manager)",
        )
    return "manager_role"
