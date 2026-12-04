"""Service layer package for DriveAlert centralized fleet backend."""

from src.backend.services.alert_service import AlertService
from src.backend.services.availability_service import DriverAvailabilityService
from src.backend.services.device_service import DeviceService
from src.backend.services.dispatch_service import DispatchService
from src.backend.services.driver_service import DriverService
from src.backend.services.exceptions import (
    BackendServiceError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from src.backend.services.monitoring_service import MonitoringService
from src.backend.services.shift_service import ShiftService
from src.backend.services.websocket_manager import FleetWebSocketManager

__all__ = [
    "AlertService",
    "BackendServiceError",
    "ConflictError",
    "DeviceService",
    "DispatchService",
    "DriverAvailabilityService",
    "DriverService",
    "FleetWebSocketManager",
    "MonitoringService",
    "NotFoundError",
    "ShiftService",
    "ValidationError",
]
