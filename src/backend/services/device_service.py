"""Device registration, heartbeat, and assignment business logic."""

from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.backend.models import Device, Driver, ensure_utc, utc_now
from src.backend.schemas import (
    ConnectionStatus,
    DeviceHeartbeatRequest,
    DeviceRegisterRequest,
    DeviceResponse,
    DriverResponse,
)
from src.backend.services.exceptions import NotFoundError
from src.backend.services.websocket_manager import FleetWebSocketManager


class DeviceService:
    """Service layer for monitoring device registration and live status."""

    def __init__(
        self, ws_manager: Optional[FleetWebSocketManager] = None
    ) -> None:
        self._ws_manager = ws_manager

    def register_device(
        self, db: Session, payload: DeviceRegisterRequest
    ) -> Tuple[Device, bool]:
        """Register a new device or refresh an existing device's configuration.

        Returns ``(device, created)``.
        """
        if payload.assigned_driver_id is not None:
            if db.get(Driver, payload.assigned_driver_id) is None:
                raise NotFoundError(
                    f"Assigned driver '{payload.assigned_driver_id}' not found"
                )

        now = utc_now()
        device = db.get(Device, payload.device_id)
        created = device is None
        previous_status = device.connection_status if device is not None else None

        if device is None:
            device = Device(
                device_id=payload.device_id,
                device_type=payload.device_type.value,
                firmware_version=payload.firmware_version,
                transport=payload.transport,
                assigned_driver_id=payload.assigned_driver_id,
                connection_status=payload.connection_status.value,
                is_simulated=payload.is_simulated,
                lead_off_active=payload.lead_off_active,
                battery_percent=payload.battery_percent,
                battery_voltage=payload.battery_voltage,
                last_seen=now,
                metadata_json=dict(payload.metadata_json),
                created_at=now,
                updated_at=now,
            )
            db.add(device)
        else:
            device.device_type = payload.device_type.value
            device.firmware_version = payload.firmware_version
            device.transport = payload.transport
            device.assigned_driver_id = payload.assigned_driver_id
            device.connection_status = payload.connection_status.value
            device.is_simulated = payload.is_simulated
            device.lead_off_active = payload.lead_off_active
            if payload.battery_percent is not None:
                device.battery_percent = payload.battery_percent
            if payload.battery_voltage is not None:
                device.battery_voltage = payload.battery_voltage
            device.last_seen = now
            device.metadata_json = {
                **(device.metadata_json or {}),
                **payload.metadata_json,
            }
            device.updated_at = now

        db.commit()
        db.refresh(device)

        if (
            created or previous_status != ConnectionStatus.CONNECTED.value
        ) and device.connection_status == ConnectionStatus.CONNECTED.value:
            self._broadcast_device_event("device_connected", device)
        elif device.connection_status == ConnectionStatus.DISCONNECTED.value:
            self._broadcast_device_event("device_disconnected", device)

        return device, created

    def record_heartbeat(
        self, db: Session, device_id: str, payload: DeviceHeartbeatRequest
    ) -> Device:
        """Update device heartbeat health fields and emit connect/disconnect events."""
        device = self.get_device(db, device_id)
        previous_status = device.connection_status
        now = ensure_utc(payload.last_seen) or utc_now()

        device.connection_status = payload.connection_status.value
        if payload.lead_off_active is not None:
            device.lead_off_active = payload.lead_off_active
        if payload.battery_percent is not None:
            device.battery_percent = payload.battery_percent
        if payload.battery_voltage is not None:
            device.battery_voltage = payload.battery_voltage
        if payload.transport is not None:
            device.transport = payload.transport
        if payload.is_simulated is not None:
            device.is_simulated = payload.is_simulated
        if payload.metadata_json is not None:
            device.metadata_json = {
                **(device.metadata_json or {}),
                **payload.metadata_json,
            }
        device.last_seen = now
        device.updated_at = utc_now()

        db.commit()
        db.refresh(device)

        if (
            payload.connection_status == ConnectionStatus.CONNECTED
            and previous_status != ConnectionStatus.CONNECTED.value
        ):
            self._broadcast_device_event("device_connected", device)
        elif payload.connection_status in {
            ConnectionStatus.DISCONNECTED,
            ConnectionStatus.ERROR,
        } and previous_status != payload.connection_status.value:
            self._broadcast_device_event("device_disconnected", device)

        return device

    def assign_driver(
        self, db: Session, device_id: str, driver_id: Optional[str]
    ) -> Device:
        """Assign or clear the driver associated with a device."""
        device = self.get_device(db, device_id)
        driver: Optional[Driver] = None
        if driver_id is not None:
            driver = db.get(Driver, driver_id)
            if driver is None:
                raise NotFoundError(f"Driver '{driver_id}' not found")

        device.assigned_driver_id = driver_id
        device.updated_at = utc_now()
        db.commit()
        db.refresh(device)

        if driver is not None and self._ws_manager is not None:
            data = DriverResponse.model_validate(driver).model_dump(mode="json")
            data["assigned_device_id"] = device.device_id
            self._ws_manager.broadcast_from_sync("driver_status_updated", data)

        return device

    def list_devices(
        self,
        db: Session,
        connection_status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Device], int]:
        """List devices with optional connection-status filter."""
        stmt = select(Device)
        count_stmt = select(func.count()).select_from(Device)
        if connection_status is not None:
            stmt = stmt.where(Device.connection_status == connection_status)
            count_stmt = count_stmt.where(
                Device.connection_status == connection_status
            )

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(Device.created_at.desc()).offset(offset).limit(limit)
            )
        )
        return items, total

    def get_device(self, db: Session, device_id: str) -> Device:
        """Fetch a device or raise ``NotFoundError``."""
        device = db.get(Device, device_id)
        if device is None:
            raise NotFoundError(f"Device '{device_id}' not found")
        return device

    def _broadcast_device_event(self, event_type: str, device: Device) -> None:
        if self._ws_manager is None:
            return
        data = DeviceResponse.model_validate(device).model_dump(mode="json")
        self._ws_manager.broadcast_from_sync(event_type, data)
