"""Monitoring session and event ingestion business logic."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Tuple
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.models import (
    Alert,
    Device,
    Driver,
    MonitoringEvent,
    MonitoringSession,
    ensure_utc,
    utc_now,
)
from src.backend.schemas import (
    AcknowledgementStatus,
    AlertLevel,
    AlertResponse,
    ConnectionStatus,
    DriverResponse,
    MonitoringEventIngestRequest,
    MonitoringEventResponse,
    SessionEndRequest,
    SessionResponse,
    SessionStartRequest,
    SessionStatus,
)
from src.backend.services.exceptions import ConflictError, NotFoundError
from src.backend.services.websocket_manager import FleetWebSocketManager


ALERT_GENERATING_LEVELS = frozenset(
    {
        AlertLevel.WARNING.value,
        AlertLevel.HIGH_PRIORITY.value,
        AlertLevel.SYSTEM.value,
    }
)


class MonitoringService:
    """Service layer for monitoring sessions, event ingestion, and alert creation."""

    def __init__(
        self, ws_manager: Optional[FleetWebSocketManager] = None
    ) -> None:
        self._ws_manager = ws_manager

    def start_session(
        self, db: Session, payload: SessionStartRequest
    ) -> MonitoringSession:
        """Create and persist an active monitoring session."""
        driver: Optional[Driver] = None
        if payload.driver_id is not None:
            driver = db.get(Driver, payload.driver_id)
            if driver is None:
                raise NotFoundError(f"Driver '{payload.driver_id}' not found")

        device: Optional[Device] = None
        if payload.device_id is not None:
            device = db.get(Device, payload.device_id)
            if device is None:
                raise NotFoundError(f"Device '{payload.device_id}' not found")

        session_id = payload.session_id or f"sess_{uuid.uuid4().hex[:12]}"
        if db.get(MonitoringSession, session_id) is not None:
            raise ConflictError(f"Session '{session_id}' already exists")

        started_at = ensure_utc(payload.started_at) or utc_now()
        session = MonitoringSession(
            session_id=session_id,
            driver_id=payload.driver_id,
            device_id=payload.device_id,
            status=SessionStatus.ACTIVE.value,
            started_at=started_at,
            metadata_json=dict(payload.metadata_json),
        )
        db.add(session)

        if driver is not None:
            driver.current_monitoring_state = "MONITORING"
            driver.updated_at = utc_now()
        if device is not None:
            device.last_seen = utc_now()
            device.updated_at = utc_now()

        db.commit()
        db.refresh(session)

        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(
                "session_started",
                SessionResponse.model_validate(session).model_dump(mode="json"),
            )
            if driver is not None:
                db.refresh(driver)
                self._ws_manager.broadcast_from_sync(
                    "driver_status_updated",
                    DriverResponse.model_validate(driver).model_dump(mode="json"),
                )

        return session

    def end_session(
        self, db: Session, session_id: str, payload: SessionEndRequest
    ) -> MonitoringSession:
        """End an active monitoring session cleanly."""
        session = self.get_session(db, session_id)
        if session.status != SessionStatus.ACTIVE.value:
            raise ConflictError(
                f"Session '{session_id}' is already {session.status}"
            )

        session.status = payload.status.value
        session.ended_at = ensure_utc(payload.ended_at) or utc_now()
        if payload.summary_notes is not None:
            session.summary_notes = payload.summary_notes

        driver: Optional[Driver] = None
        if session.driver_id is not None:
            driver = db.get(Driver, session.driver_id)
            if driver is not None:
                driver.current_monitoring_state = "IDLE"
                driver.updated_at = utc_now()

        db.commit()
        db.refresh(session)

        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(
                "session_ended",
                SessionResponse.model_validate(session).model_dump(mode="json"),
            )
            if driver is not None:
                db.refresh(driver)
                self._ws_manager.broadcast_from_sync(
                    "driver_status_updated",
                    DriverResponse.model_validate(driver).model_dump(mode="json"),
                )

        return session

    def list_sessions(
        self,
        db: Session,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[MonitoringSession], int]:
        """List monitoring sessions with optional filters and pagination."""
        stmt = select(MonitoringSession)
        count_stmt = select(func.count()).select_from(MonitoringSession)
        if driver_id is not None:
            stmt = stmt.where(MonitoringSession.driver_id == driver_id)
            count_stmt = count_stmt.where(
                MonitoringSession.driver_id == driver_id
            )
        if device_id is not None:
            stmt = stmt.where(MonitoringSession.device_id == device_id)
            count_stmt = count_stmt.where(
                MonitoringSession.device_id == device_id
            )
        if status is not None:
            stmt = stmt.where(MonitoringSession.status == status)
            count_stmt = count_stmt.where(MonitoringSession.status == status)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(MonitoringSession.started_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        return items, total

    def get_session(self, db: Session, session_id: str) -> MonitoringSession:
        """Fetch a monitoring session or raise ``NotFoundError``."""
        session = db.get(MonitoringSession, session_id)
        if session is None:
            raise NotFoundError(f"Monitoring session '{session_id}' not found")
        return session

    def ingest_event(
        self, db: Session, payload: MonitoringEventIngestRequest
    ) -> Tuple[MonitoringEvent, Optional[Alert], bool]:
        """Persist a monitoring event idempotently by ``event_id``.

        Creates a linked ``Alert`` when ``alert_level`` requires attention
        (``WARNING``, ``HIGH_PRIORITY``, or ``SYSTEM``) or when
        ``active_alert`` metadata is included. Broadcasts live WebSocket events
        only after the database transaction succeeds.
        """
        existing = db.scalar(
            select(MonitoringEvent).where(
                MonitoringEvent.event_id == payload.event_id
            )
        )
        if existing is not None:
            return existing, existing.alert, True

        session = self.get_session(db, payload.session_id)
        driver_id = payload.driver_id or session.driver_id
        device_id = payload.device_id or session.device_id

        driver: Optional[Driver] = None
        if driver_id is not None:
            driver = db.get(Driver, driver_id)
            if driver is None:
                raise NotFoundError(f"Driver '{driver_id}' not found")

        device: Optional[Device] = None
        if device_id is not None:
            device = db.get(Device, device_id)
            if device is None:
                raise NotFoundError(f"Device '{device_id}' not found")

        now = utc_now()
        event_ts = ensure_utc(payload.timestamp) or now
        event = MonitoringEvent(
            event_id=payload.event_id,
            session_id=session.session_id,
            driver_id=driver_id,
            device_id=device_id,
            timestamp=event_ts,
            received_at=now,
            window_id=payload.window_id,
            window_index=payload.window_index,
            decision_state=payload.decision_state,
            alert_level=payload.alert_level.value,
            explanation=payload.explanation,
            contributing_modalities=list(payload.contributing_modalities),
            signal_quality=dict(payload.signal_quality),
            model_outputs=dict(payload.model_outputs),
            acknowledgement_status=payload.acknowledgement_status.value,
        )
        db.add(event)

        alert: Optional[Alert] = None
        if (
            payload.alert_level.value in ALERT_GENERATING_LEVELS
            or payload.active_alert is not None
        ):
            requested_alert_id = (
                payload.active_alert.alert_id if payload.active_alert else None
            )
            alert_id = requested_alert_id or f"alt_{uuid.uuid4().hex[:12]}"
            if db.get(Alert, alert_id) is not None:
                alert_id = f"{alert_id}_{uuid.uuid4().hex[:6]}"

            level = (
                payload.active_alert.level.value
                if payload.active_alert and payload.active_alert.level
                else payload.alert_level.value
            )
            decision_state = (
                payload.active_alert.decision_state
                if payload.active_alert and payload.active_alert.decision_state
                else payload.decision_state
            )
            reason = (
                payload.active_alert.reason
                if payload.active_alert and payload.active_alert.reason
                else payload.explanation
            ) or decision_state

            alert = Alert(
                alert_id=alert_id,
                event_id=event.event_id,
                session_id=session.session_id,
                driver_id=driver_id,
                device_id=device_id,
                level=level,
                decision_state=decision_state,
                reason=reason,
                acknowledgement_status=AcknowledgementStatus.UNACKNOWLEDGED.value,
                created_at=now,
                updated_at=now,
            )
            db.add(alert)

        driver_changed = False
        if driver is not None:
            if driver.current_monitoring_state != payload.decision_state:
                driver.current_monitoring_state = payload.decision_state
                driver.updated_at = now
                driver_changed = True

        if device is not None:
            device.last_seen = now
            if device.connection_status == ConnectionStatus.DISCONNECTED.value:
                device.connection_status = ConnectionStatus.CONNECTED.value
            device.updated_at = now

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            dedup = db.scalar(
                select(MonitoringEvent).where(
                    MonitoringEvent.event_id == payload.event_id
                )
            )
            if dedup is not None:
                return dedup, dedup.alert, True
            raise

        db.refresh(event)
        if alert is not None:
            db.refresh(alert)

        if self._ws_manager is not None:
            event_data = MonitoringEventResponse.model_validate(event).model_dump(
                mode="json"
            )
            if alert is not None:
                event_data["alert_id"] = alert.alert_id
            self._ws_manager.broadcast_from_sync("monitoring_event", event_data)

            if alert is not None:
                self._ws_manager.broadcast_from_sync(
                    "fatigue_alert_created",
                    AlertResponse.model_validate(alert).model_dump(mode="json"),
                )

            if driver_changed and driver is not None:
                db.refresh(driver)
                self._ws_manager.broadcast_from_sync(
                    "driver_status_updated",
                    DriverResponse.model_validate(driver).model_dump(mode="json"),
                )

        return event, alert, False

    def list_events(
        self,
        db: Session,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        alert_level: Optional[str] = None,
        decision_state: Optional[str] = None,
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[MonitoringEvent], int]:
        """List persisted monitoring events with filters and pagination."""
        stmt = select(MonitoringEvent)
        count_stmt = select(func.count()).select_from(MonitoringEvent)

        if driver_id is not None:
            stmt = stmt.where(MonitoringEvent.driver_id == driver_id)
            count_stmt = count_stmt.where(MonitoringEvent.driver_id == driver_id)
        if device_id is not None:
            stmt = stmt.where(MonitoringEvent.device_id == device_id)
            count_stmt = count_stmt.where(MonitoringEvent.device_id == device_id)
        if session_id is not None:
            stmt = stmt.where(MonitoringEvent.session_id == session_id)
            count_stmt = count_stmt.where(MonitoringEvent.session_id == session_id)
        if alert_level is not None:
            stmt = stmt.where(MonitoringEvent.alert_level == alert_level)
            count_stmt = count_stmt.where(
                MonitoringEvent.alert_level == alert_level
            )
        if decision_state is not None:
            stmt = stmt.where(MonitoringEvent.decision_state == decision_state)
            count_stmt = count_stmt.where(
                MonitoringEvent.decision_state == decision_state
            )
        if since is not None:
            since_utc = ensure_utc(since)
            stmt = stmt.where(MonitoringEvent.timestamp >= since_utc)
            count_stmt = count_stmt.where(MonitoringEvent.timestamp >= since_utc)
        if until is not None:
            until_utc = ensure_utc(until)
            stmt = stmt.where(MonitoringEvent.timestamp <= until_utc)
            count_stmt = count_stmt.where(MonitoringEvent.timestamp <= until_utc)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(
                    MonitoringEvent.timestamp.desc(), MonitoringEvent.id.desc()
                )
                .offset(offset)
                .limit(limit)
            )
        )
        return items, total

    def get_event(self, db: Session, event_id: str) -> MonitoringEvent:
        """Fetch a single monitoring event by ``event_id``."""
        event = db.scalar(
            select(MonitoringEvent).where(MonitoringEvent.event_id == event_id)
        )
        if event is None:
            raise NotFoundError(f"Monitoring event '{event_id}' not found")
        return event
