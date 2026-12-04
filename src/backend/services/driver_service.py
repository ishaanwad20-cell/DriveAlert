"""Driver management business logic for the DriveAlert fleet backend."""

from __future__ import annotations

from typing import List, Optional, Tuple
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.models import Driver, utc_now
from src.backend.schemas import DriverCreate, DriverResponse, DriverUpdate
from src.backend.services.exceptions import ConflictError, NotFoundError
from src.backend.services.websocket_manager import FleetWebSocketManager


class DriverService:
    """Service layer for fleet driver creation, updates, and lookup."""

    def __init__(
        self, ws_manager: Optional[FleetWebSocketManager] = None
    ) -> None:
        self._ws_manager = ws_manager

    def create_driver(self, db: Session, payload: DriverCreate) -> Driver:
        """Create a new driver, enforcing unique ``employee_code`` and ``driver_id``."""
        existing_code = db.scalar(
            select(Driver).where(Driver.employee_code == payload.employee_code)
        )
        if existing_code is not None:
            raise ConflictError(
                f"Driver with employee_code '{payload.employee_code}' already exists"
            )

        driver_id = payload.driver_id or f"drv_{uuid.uuid4().hex[:10]}"
        if db.get(Driver, driver_id) is not None:
            raise ConflictError(f"Driver '{driver_id}' already exists")

        now = utc_now()
        driver = Driver(
            driver_id=driver_id,
            full_name=payload.full_name,
            employee_code=payload.employee_code,
            phone=payload.phone,
            vehicle_id=payload.vehicle_id,
            shift_status=payload.shift_status.value,
            current_monitoring_state=payload.current_monitoring_state,
            created_at=now,
            updated_at=now,
        )
        db.add(driver)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Driver conflicts with an existing record") from exc
        db.refresh(driver)

        self._broadcast_driver_status(driver)
        return driver

    def list_drivers(
        self,
        db: Session,
        shift_status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Driver], int]:
        """List fleet drivers with optional shift filter and pagination."""
        stmt = select(Driver)
        count_stmt = select(func.count()).select_from(Driver)
        if shift_status is not None:
            stmt = stmt.where(Driver.shift_status == shift_status)
            count_stmt = count_stmt.where(Driver.shift_status == shift_status)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(Driver.created_at.desc()).offset(offset).limit(limit)
            )
        )
        return items, total

    def get_driver(self, db: Session, driver_id: str) -> Driver:
        """Fetch a single driver or raise ``NotFoundError``."""
        driver = db.get(Driver, driver_id)
        if driver is None:
            raise NotFoundError(f"Driver '{driver_id}' not found")
        return driver

    def update_driver(
        self, db: Session, driver_id: str, payload: DriverUpdate
    ) -> Driver:
        """Partially update driver profile or shift/monitoring status."""
        driver = self.get_driver(db, driver_id)
        if payload.full_name is not None:
            driver.full_name = payload.full_name
        if payload.phone is not None:
            driver.phone = payload.phone
        if payload.vehicle_id is not None:
            driver.vehicle_id = payload.vehicle_id
        if payload.shift_status is not None:
            driver.shift_status = payload.shift_status.value
        if payload.current_monitoring_state is not None:
            driver.current_monitoring_state = payload.current_monitoring_state
        driver.updated_at = utc_now()

        db.commit()
        db.refresh(driver)
        self._broadcast_driver_status(driver)
        return driver

    def _broadcast_driver_status(self, driver: Driver) -> None:
        if self._ws_manager is None:
            return
        data = DriverResponse.model_validate(driver).model_dump(mode="json")
        self._ws_manager.broadcast_from_sync("driver_status_updated", data)
