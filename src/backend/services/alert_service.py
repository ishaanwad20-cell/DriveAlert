"""Alert lifecycle queries, acknowledgement, and resolution business logic."""

from __future__ import annotations

from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.backend.models import Alert, MonitoringEvent, utc_now
from src.backend.schemas import AcknowledgementStatus, AlertActionRequest, AlertResponse
from src.backend.services.exceptions import ConflictError, NotFoundError
from src.backend.services.websocket_manager import FleetWebSocketManager


class AlertService:
    """Service layer for querying and managing driver/system alert lifecycles."""

    def __init__(
        self, ws_manager: Optional[FleetWebSocketManager] = None
    ) -> None:
        self._ws_manager = ws_manager

    def list_alerts(
        self,
        db: Session,
        acknowledgement_status: Optional[str] = None,
        level: Optional[str] = None,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[Alert], int]:
        """List alerts with optional filters and pagination."""
        stmt = select(Alert)
        count_stmt = select(func.count()).select_from(Alert)

        if acknowledgement_status is not None:
            stmt = stmt.where(
                Alert.acknowledgement_status == acknowledgement_status
            )
            count_stmt = count_stmt.where(
                Alert.acknowledgement_status == acknowledgement_status
            )
        if level is not None:
            stmt = stmt.where(Alert.level == level)
            count_stmt = count_stmt.where(Alert.level == level)
        if driver_id is not None:
            stmt = stmt.where(Alert.driver_id == driver_id)
            count_stmt = count_stmt.where(Alert.driver_id == driver_id)
        if device_id is not None:
            stmt = stmt.where(Alert.device_id == device_id)
            count_stmt = count_stmt.where(Alert.device_id == device_id)
        if session_id is not None:
            stmt = stmt.where(Alert.session_id == session_id)
            count_stmt = count_stmt.where(Alert.session_id == session_id)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(Alert.created_at.desc()).offset(offset).limit(limit)
            )
        )
        return items, total

    def get_alert(self, db: Session, alert_id: str) -> Alert:
        """Fetch an alert by ``alert_id`` or raise ``NotFoundError``."""
        alert = db.get(Alert, alert_id)
        if alert is None:
            raise NotFoundError(f"Alert '{alert_id}' not found")
        return alert

    def acknowledge_alert(
        self, db: Session, alert_id: str, payload: AlertActionRequest
    ) -> Alert:
        """Mark an active alert as ``ACKNOWLEDGED`` and broadcast update."""
        alert = self.get_alert(db, alert_id)
        if alert.acknowledgement_status == AcknowledgementStatus.RESOLVED.value:
            raise ConflictError(
                f"Alert '{alert_id}' is already RESOLVED and cannot be acknowledged"
            )

        now = utc_now()
        alert.acknowledgement_status = AcknowledgementStatus.ACKNOWLEDGED.value
        alert.acknowledged_by = payload.actor_id
        alert.acknowledged_at = now
        if payload.notes:
            alert.resolution_notes = payload.notes
        alert.updated_at = now

        event = db.scalar(
            select(MonitoringEvent).where(
                MonitoringEvent.event_id == alert.event_id
            )
        )
        if event is not None:
            event.acknowledgement_status = AcknowledgementStatus.ACKNOWLEDGED.value

        db.commit()
        db.refresh(alert)

        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(
                "alert_acknowledged",
                AlertResponse.model_validate(alert).model_dump(mode="json"),
            )
        return alert

    def resolve_alert(
        self, db: Session, alert_id: str, payload: AlertActionRequest
    ) -> Alert:
        """Mark an alert as ``RESOLVED`` and broadcast update."""
        alert = self.get_alert(db, alert_id)
        if alert.acknowledgement_status == AcknowledgementStatus.RESOLVED.value:
            raise ConflictError(f"Alert '{alert_id}' is already RESOLVED")

        now = utc_now()
        alert.acknowledgement_status = AcknowledgementStatus.RESOLVED.value
        alert.resolved_by = payload.actor_id
        alert.resolved_at = now
        if payload.notes is not None:
            alert.resolution_notes = payload.notes
        alert.updated_at = now

        event = db.scalar(
            select(MonitoringEvent).where(
                MonitoringEvent.event_id == alert.event_id
            )
        )
        if event is not None:
            event.acknowledgement_status = AcknowledgementStatus.RESOLVED.value

        db.commit()
        db.refresh(alert)

        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(
                "alert_resolved",
                AlertResponse.model_validate(alert).model_dump(mode="json"),
            )
        return alert
