"""SQLAlchemy 2.x ORM models for the DriveAlert fleet monitoring backend.

All timestamps are persisted in UTC. Raw camera frames and raw ECG sample
waveforms are explicitly excluded from database persistence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.backend.database import Base


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize naive datetimes (such as those loaded from SQLite) to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Driver(Base):
    """Fleet driver profile and current monitoring/shift state."""

    __tablename__ = "drivers"

    driver_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    employee_code: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    vehicle_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    shift_status: Mapped[str] = mapped_column(
        String(32), default="OFF_DUTY", nullable=False, index=True
    )
    current_monitoring_state: Mapped[str] = mapped_column(
        String(64), default="IDLE", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    devices: Mapped[List["Device"]] = relationship(
        "Device", back_populates="assigned_driver"
    )
    sessions: Mapped[List["MonitoringSession"]] = relationship(
        "MonitoringSession", back_populates="driver"
    )


class Device(Base):
    """Registered DriveAlert monitoring device (simulated, prototype, or ESP32)."""

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_type: Mapped[str] = mapped_column(
        String(32), default="SIMULATED", nullable=False
    )
    firmware_version: Mapped[str] = mapped_column(
        String(32), default="0.0.0", nullable=False
    )
    transport: Mapped[str] = mapped_column(
        String(64), default="http", nullable=False
    )
    assigned_driver_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    connection_status: Mapped[str] = mapped_column(
        String(32), default="DISCONNECTED", nullable=False, index=True
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    lead_off_active: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    battery_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    battery_voltage: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    assigned_driver: Mapped[Optional[Driver]] = relationship(
        "Driver", back_populates="devices"
    )
    sessions: Mapped[List["MonitoringSession"]] = relationship(
        "MonitoringSession", back_populates="device"
    )


class MonitoringSession(Base):
    """Logical monitoring session linking a device and/or driver over time."""

    __tablename__ = "monitoring_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    driver_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    device_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("devices.device_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32), default="ACTIVE", nullable=False, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    summary_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )

    driver: Mapped[Optional[Driver]] = relationship(
        "Driver", back_populates="sessions"
    )
    device: Mapped[Optional[Device]] = relationship(
        "Device", back_populates="sessions"
    )
    events: Mapped[List["MonitoringEvent"]] = relationship(
        "MonitoringEvent", back_populates="session"
    )


class MonitoringEvent(Base):
    """Compact telemetry and fatigue decision event from a monitoring pipeline."""

    __tablename__ = "monitoring_events"
    __table_args__ = (
        Index("ix_monitoring_events_device_ts", "device_id", "timestamp"),
        Index("ix_monitoring_events_driver_ts", "driver_id", "timestamp"),
        Index("ix_monitoring_events_session_ts", "session_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        String(96), unique=True, index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("monitoring_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    device_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("devices.device_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    window_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    window_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    decision_state: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )
    alert_level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    contributing_modalities: Mapped[List[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    signal_quality: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    model_outputs: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    acknowledgement_status: Mapped[str] = mapped_column(
        String(32), default="UNACKNOWLEDGED", nullable=False
    )

    session: Mapped[MonitoringSession] = relationship(
        "MonitoringSession", back_populates="events"
    )
    alert: Mapped[Optional["Alert"]] = relationship(
        "Alert", back_populates="event", uselist=False
    )


class Alert(Base):
    """Actionable alert lifecycle record generated from monitoring events."""

    __tablename__ = "alerts"
    __table_args__ = (
        Index("ix_alerts_status_created", "acknowledgement_status", "created_at"),
    )

    alert_id: Mapped[str] = mapped_column(String(96), primary_key=True)
    event_id: Mapped[str] = mapped_column(
        String(96),
        ForeignKey("monitoring_events.event_id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("monitoring_sessions.session_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    device_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("devices.device_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    decision_state: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    acknowledgement_status: Mapped[str] = mapped_column(
        String(32), default="UNACKNOWLEDGED", nullable=False, index=True
    )
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(96), nullable=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_by: Mapped[Optional[str]] = mapped_column(String(96), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    event: Mapped[MonitoringEvent] = relationship(
        "MonitoringEvent", back_populates="alert"
    )


class DriverOperationalProfile(Base):
    """Additive operational profile (employment status & qualifications) for a driver."""

    __tablename__ = "driver_operational_profiles"

    driver_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="CASCADE"),
        primary_key=True,
    )
    employment_status: Mapped[str] = mapped_column(
        String(32), default="ACTIVE", nullable=False, index=True
    )
    qualifications_json: Mapped[List[str]] = mapped_column(
        JSON, default=lambda: ["STANDARD"], nullable=False
    )
    home_base: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class Shift(Base):
    """Scheduled fleet operating shift with break schedule and staffing target."""

    __tablename__ = "shifts"
    __table_args__ = (
        Index("ix_shifts_status_window", "status", "start_time", "end_time"),
    )

    shift_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    shift_name: Mapped[str] = mapped_column(String(140), nullable=False)
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    end_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default="SCHEDULED", nullable=False, index=True
    )
    required_drivers: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    vehicle_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    required_qualification: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )
    break_schedule: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    assignments: Mapped[List["ShiftAssignment"]] = relationship(
        "ShiftAssignment", back_populates="shift", cascade="all, delete-orphan"
    )


class ShiftAssignment(Base):
    """Tracks driver-to-shift assignment and actual check-in/check-out attendance."""

    __tablename__ = "shift_assignments"
    __table_args__ = (
        Index("ix_shift_assignments_driver_status", "driver_id", "assignment_status"),
        Index("ix_shift_assignments_shift_driver", "shift_id", "driver_id"),
    )

    assignment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    shift_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("shifts.shift_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assignment_status: Mapped[str] = mapped_column(
        String(32), default="ASSIGNED", nullable=False, index=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    checked_in_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    checked_out_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assigned_by: Mapped[Optional[str]] = mapped_column(String(96), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    shift: Mapped[Shift] = relationship("Shift", back_populates="assignments")
    driver: Mapped[Driver] = relationship("Driver")


class DispatchRequest(Base):
    """Manager-created route/trip dispatch request needing an assigned driver."""

    __tablename__ = "dispatch_requests"
    __table_args__ = (
        Index("ix_dispatch_requests_status_start", "status", "scheduled_start"),
    )

    request_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    route_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    vehicle_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    required_qualification: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True
    )
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    scheduled_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    priority: Mapped[str] = mapped_column(
        String(24), default="NORMAL", nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default="OPEN", nullable=False, index=True
    )
    assigned_driver_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[Optional[str]] = mapped_column(String(96), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(96), unique=True, nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    assignments: Mapped[List["DispatchAssignment"]] = relationship(
        "DispatchAssignment", back_populates="request", cascade="all, delete-orphan"
    )


class DispatchAssignment(Base):
    """Immutable audit log of manager-confirmed dispatch assignments and overrides."""

    __tablename__ = "dispatch_assignments"
    __table_args__ = (
        Index("ix_dispatch_assignments_driver_status", "driver_id", "status"),
        Index("ix_dispatch_assignments_req_status", "request_id", "status"),
    )

    dispatch_assignment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("dispatch_requests.request_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("drivers.driver_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    decision_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32), default="ACTIVE", nullable=False, index=True
    )
    recommended_rank: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    recommendation_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    was_top_recommendation: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    override_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    safety_review_acknowledged: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    explanation_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    factor_breakdown: Mapped[Dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    decided_by: Mapped[str] = mapped_column(String(96), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False, index=True
    )
    idempotency_key: Mapped[Optional[str]] = mapped_column(
        String(96), unique=True, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    request: Mapped[DispatchRequest] = relationship(
        "DispatchRequest", back_populates="assignments"
    )
    driver: Mapped[Driver] = relationship("Driver")
