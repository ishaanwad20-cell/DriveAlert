"""Pydantic v2 request and response schemas for the DriveAlert backend API."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


FORBIDDEN_RAW_MEDIA_FIELDS = frozenset(
    {
        "raw_frame",
        "frame_bytes",
        "frame_data",
        "video_frame",
        "image_bytes",
        "raw_ecg",
        "ecg_waveform",
        "ecg_samples",
        "raw_ecg_samples",
    }
)


def _utc_dt(value: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime responses carry UTC timezone info cleanly."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _reject_forbidden_media_keys(payload: Dict[str, Any], location: str) -> None:
    """Reject raw video/ECG blob fields so heavy media stays off the fleet backend."""
    overlap = FORBIDDEN_RAW_MEDIA_FIELDS.intersection(payload.keys())
    if overlap:
        joined = ", ".join(sorted(overlap))
        raise ValueError(
            f"Raw media fields ({joined}) are not permitted in {location}"
        )


class ShiftStatus(str, Enum):
    OFF_DUTY = "OFF_DUTY"
    ON_DUTY = "ON_DUTY"
    DRIVING = "DRIVING"
    BREAK = "BREAK"


class DeviceType(str, Enum):
    SIMULATED = "SIMULATED"
    DESKTOP_PROTOTYPE = "DESKTOP_PROTOTYPE"
    ESP32 = "ESP32"


class ConnectionStatus(str, Enum):
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    RECONNECTING = "RECONNECTING"
    ERROR = "ERROR"


class SessionStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"
    INTERRUPTED = "INTERRUPTED"


class AlertLevel(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    HIGH_PRIORITY = "HIGH_PRIORITY"
    SYSTEM = "SYSTEM"


class AcknowledgementStatus(str, Enum):
    UNACKNOWLEDGED = "UNACKNOWLEDGED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class HealthResponse(BaseModel):
    """Health check response summarizing database and WebSocket readiness."""

    status: str = "ok"
    database_status: str = "ok"
    websocket_clients: int = 0
    timestamp: datetime


class DriverCreate(BaseModel):
    """Payload to create a new fleet driver."""

    driver_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    full_name: str = Field(..., min_length=1, max_length=120)
    employee_code: str = Field(..., min_length=1, max_length=64)
    phone: Optional[str] = Field(default=None, max_length=32)
    vehicle_id: Optional[str] = Field(default=None, max_length=64)
    shift_status: ShiftStatus = ShiftStatus.OFF_DUTY
    current_monitoring_state: str = Field(default="IDLE", max_length=64)


class DriverUpdate(BaseModel):
    """Partial update payload for a fleet driver."""

    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=32)
    vehicle_id: Optional[str] = Field(default=None, max_length=64)
    shift_status: Optional[ShiftStatus] = None
    current_monitoring_state: Optional[str] = Field(default=None, max_length=64)


class DriverResponse(BaseModel):
    """Serialized driver record."""

    model_config = ConfigDict(from_attributes=True)

    driver_id: str
    full_name: str
    employee_code: str
    phone: Optional[str] = None
    vehicle_id: Optional[str] = None
    shift_status: str
    current_monitoring_state: str
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]


class DeviceRegisterRequest(BaseModel):
    """Register or refresh metadata for a DriveAlert monitoring device."""

    device_id: str = Field(..., min_length=1, max_length=64)
    device_type: DeviceType = DeviceType.SIMULATED
    firmware_version: str = Field(default="0.1.0", max_length=32)
    transport: str = Field(default="http", max_length=64)
    assigned_driver_id: Optional[str] = Field(default=None, max_length=64)
    connection_status: ConnectionStatus = ConnectionStatus.CONNECTED
    is_simulated: bool = True
    lead_off_active: bool = False
    battery_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    battery_voltage: Optional[float] = Field(default=None, ge=0.0, le=20.0)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata_json")
    @classmethod
    def _validate_metadata(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        _reject_forbidden_media_keys(v, "device metadata_json")
        return v


class DeviceHeartbeatRequest(BaseModel):
    """Heartbeat/status update from a monitoring device or Module 8 manager."""

    connection_status: ConnectionStatus = ConnectionStatus.CONNECTED
    lead_off_active: Optional[bool] = None
    battery_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    battery_voltage: Optional[float] = Field(default=None, ge=0.0, le=20.0)
    transport: Optional[str] = Field(default=None, max_length=64)
    is_simulated: Optional[bool] = None
    last_seen: Optional[datetime] = None
    metadata_json: Optional[Dict[str, Any]] = None

    @field_validator("metadata_json")
    @classmethod
    def _validate_metadata(
        cls, v: Optional[Dict[str, Any]]
    ) -> Optional[Dict[str, Any]]:
        if v is not None:
            _reject_forbidden_media_keys(v, "device heartbeat metadata_json")
        return v


class DeviceAssignRequest(BaseModel):
    """Assign or unassign a driver to/from a registered device."""

    driver_id: Optional[str] = Field(default=None, max_length=64)


class DeviceResponse(BaseModel):
    """Serialized monitoring device record."""

    model_config = ConfigDict(from_attributes=True)

    device_id: str
    device_type: str
    firmware_version: str
    transport: str
    assigned_driver_id: Optional[str] = None
    connection_status: str
    is_simulated: bool
    lead_off_active: bool
    battery_percent: Optional[float] = None
    battery_voltage: Optional[float] = None
    last_seen: Optional[datetime] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    @field_validator("last_seen", "created_at", "updated_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class SessionStartRequest(BaseModel):
    """Start a new driver/device monitoring session."""

    session_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    driver_id: Optional[str] = Field(default=None, max_length=64)
    device_id: Optional[str] = Field(default=None, max_length=64)
    started_at: Optional[datetime] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("metadata_json")
    @classmethod
    def _validate_metadata(cls, v: Dict[str, Any]) -> Dict[str, Any]:
        _reject_forbidden_media_keys(v, "session metadata_json")
        return v


class SessionEndRequest(BaseModel):
    """End an active monitoring session."""

    status: SessionStatus = SessionStatus.ENDED
    ended_at: Optional[datetime] = None
    summary_notes: Optional[str] = Field(default=None, max_length=1000)


class SessionResponse(BaseModel):
    """Serialized monitoring session record."""

    model_config = ConfigDict(from_attributes=True)

    session_id: str
    driver_id: Optional[str] = None
    device_id: Optional[str] = None
    status: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    summary_notes: Optional[str] = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("started_at", "ended_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class ActiveAlertPayload(BaseModel):
    """Optional nested active_alert block produced by Module 7 DecisionEvent."""

    alert_id: Optional[str] = Field(default=None, max_length=96)
    level: Optional[AlertLevel] = None
    decision_state: Optional[str] = Field(default=None, max_length=64)
    reason: Optional[str] = Field(default=None, max_length=1000)
    acknowledgement_status: Optional[AcknowledgementStatus] = None


class MonitoringEventIngestRequest(BaseModel):
    """Event payload ingested from Module 7 DecisionEngine or simulated device.

    Matches Module 7 ``DecisionEvent.to_dict()`` while allowing optional
    ``driver_id`` and ``device_id`` context fields and rejecting raw blobs.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=1, max_length=96)
    session_id: str = Field(..., min_length=1, max_length=64)
    driver_id: Optional[str] = Field(default=None, max_length=64)
    device_id: Optional[str] = Field(default=None, max_length=64)
    timestamp: datetime
    monotonic_sec: Optional[float] = None
    window_id: Optional[str] = Field(default=None, max_length=64)
    window_index: Optional[int] = Field(default=None, ge=0)
    decision_state: str = Field(..., min_length=1, max_length=64)
    alert_level: AlertLevel
    explanation: str = Field(default="", max_length=2000)
    contributing_modalities: List[str] = Field(default_factory=list)
    signal_quality: Dict[str, Any] = Field(default_factory=dict)
    model_outputs: Dict[str, Any] = Field(default_factory=dict)
    active_alert: Optional[ActiveAlertPayload] = None
    acknowledgement_status: AcknowledgementStatus = AcknowledgementStatus.UNACKNOWLEDGED

    @model_validator(mode="after")
    def _validate_no_raw_media(self) -> "MonitoringEventIngestRequest":
        _reject_forbidden_media_keys(self.signal_quality, "signal_quality")
        _reject_forbidden_media_keys(self.model_outputs, "model_outputs")
        return self


class MonitoringEventResponse(BaseModel):
    """Serialized monitoring event record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str
    session_id: str
    driver_id: Optional[str] = None
    device_id: Optional[str] = None
    timestamp: datetime
    received_at: datetime
    window_id: Optional[str] = None
    window_index: Optional[int] = None
    decision_state: str
    alert_level: str
    explanation: str
    contributing_modalities: List[str]
    signal_quality: Dict[str, Any]
    model_outputs: Dict[str, Any]
    acknowledgement_status: str

    @field_validator("timestamp", "received_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]


class AlertResponse(BaseModel):
    """Serialized fleet alert lifecycle record."""

    model_config = ConfigDict(from_attributes=True)

    alert_id: str
    event_id: str
    session_id: str
    driver_id: Optional[str] = None
    device_id: Optional[str] = None
    level: str
    decision_state: str
    reason: str
    acknowledgement_status: str
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    resolved_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolution_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "acknowledged_at", "resolved_at", "created_at", "updated_at", mode="after"
    )
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class MonitoringEventIngestResponse(BaseModel):
    """Result returned by POST /api/monitoring/events (supports idempotency)."""

    deduplicated: bool = False
    event: MonitoringEventResponse
    alert: Optional[AlertResponse] = None


class AlertActionRequest(BaseModel):
    """Manager authorization payload for alert acknowledge/resolve actions."""

    actor_id: str = Field(..., min_length=1, max_length=96)
    notes: Optional[str] = Field(default=None, max_length=1000)


T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated collection wrapper."""

    items: List[T]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Module 11: Shift Management, Driver Availability & Smart Dispatch Schemas
# ---------------------------------------------------------------------------


class EmploymentStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ON_LEAVE = "ON_LEAVE"
    SUSPENDED = "SUSPENDED"
    INACTIVE = "INACTIVE"


class ScheduledShiftStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class ShiftAssignmentStatus(str, Enum):
    ASSIGNED = "ASSIGNED"
    CHECKED_IN = "CHECKED_IN"
    CHECKED_OUT = "CHECKED_OUT"
    UNASSIGNED = "UNASSIGNED"
    NO_SHOW = "NO_SHOW"


class DispatchPriority(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class DispatchRequestStatus(str, Enum):
    OPEN = "OPEN"
    ASSIGNED = "ASSIGNED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


class DispatchDecisionType(str, Enum):
    CONFIRMED = "CONFIRMED"
    OVERRIDDEN = "OVERRIDDEN"
    CANCELLED = "CANCELLED"


class BreakWindowPayload(BaseModel):
    """Scheduled break window inside an operating shift."""

    break_id: Optional[str] = Field(default=None, max_length=64)
    label: str = Field(default="Scheduled Rest Break", min_length=1, max_length=80)
    start_time: datetime
    end_time: datetime

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]

    @model_validator(mode="after")
    def _validate_order(self) -> "BreakWindowPayload":
        if self.end_time <= self.start_time:
            raise ValueError("Break end_time must be strictly after start_time")
        return self


def _validate_breaks_within_shift(
    shift_start: datetime,
    shift_end: datetime,
    breaks: List[BreakWindowPayload],
) -> None:
    ordered = sorted(breaks, key=lambda b: b.start_time)
    for idx, brk in enumerate(ordered):
        if brk.start_time < shift_start or brk.end_time > shift_end:
            raise ValueError(
                f"Break '{brk.label}' must fall within the shift window"
            )
        if idx > 0 and brk.start_time < ordered[idx - 1].end_time:
            raise ValueError(
                f"Break '{brk.label}' overlaps an earlier scheduled break"
            )


class ShiftCreate(BaseModel):
    """Create a scheduled driver shift with optional breaks and initial drivers."""

    shift_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    shift_name: str = Field(..., min_length=1, max_length=140)
    start_time: datetime
    end_time: datetime
    required_drivers: int = Field(default=1, ge=1, le=100)
    vehicle_id: Optional[str] = Field(default=None, max_length=64)
    required_qualification: Optional[str] = Field(default=None, max_length=64)
    break_schedule: List[BreakWindowPayload] = Field(default_factory=list)
    driver_ids: List[str] = Field(default_factory=list)
    status: ScheduledShiftStatus = ScheduledShiftStatus.SCHEDULED
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]

    @model_validator(mode="after")
    def _validate_window(self) -> "ShiftCreate":
        if self.end_time <= self.start_time:
            raise ValueError("Shift end_time must be strictly after start_time")
        _validate_breaks_within_shift(
            self.start_time, self.end_time, self.break_schedule
        )
        return self


class ShiftUpdate(BaseModel):
    """Partial update payload for an existing shift."""

    shift_name: Optional[str] = Field(default=None, min_length=1, max_length=140)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    required_drivers: Optional[int] = Field(default=None, ge=1, le=100)
    vehicle_id: Optional[str] = Field(default=None, max_length=64)
    required_qualification: Optional[str] = Field(default=None, max_length=64)
    break_schedule: Optional[List[BreakWindowPayload]] = None
    status: Optional[ScheduledShiftStatus] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class ShiftAssignDriverRequest(BaseModel):
    """Assign a driver to a scheduled shift."""

    driver_id: str = Field(..., min_length=1, max_length=64)
    actor_id: str = Field(default="fleet_manager", min_length=1, max_length=96)
    notes: Optional[str] = Field(default=None, max_length=500)


class ShiftCheckActionRequest(BaseModel):
    """Record driver check-in or check-out against an assigned shift."""

    driver_id: str = Field(..., min_length=1, max_length=64)
    timestamp: Optional[datetime] = None
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("timestamp", mode="after")
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class ShiftAssignmentResponse(BaseModel):
    """Serialized driver shift assignment and attendance timestamps."""

    model_config = ConfigDict(from_attributes=True)

    assignment_id: str
    shift_id: str
    driver_id: str
    driver_name: Optional[str] = None
    employee_code: Optional[str] = None
    assignment_status: str
    assigned_at: datetime
    checked_in_at: Optional[datetime] = None
    checked_out_at: Optional[datetime] = None
    missed_check_in: bool = False
    assigned_by: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "assigned_at", "checked_in_at", "checked_out_at", "created_at", "updated_at", mode="after"
    )
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class ShiftResponse(BaseModel):
    """Serialized shift record with assigned drivers, breaks, and coverage metrics."""

    shift_id: str
    shift_name: str
    start_time: datetime
    end_time: datetime
    status: str
    required_drivers: int
    assigned_count: int
    checked_in_count: int
    missed_check_in_count: int
    coverage_pct: float
    vehicle_id: Optional[str] = None
    required_qualification: Optional[str] = None
    break_schedule: List[Dict[str, Any]] = Field(default_factory=list)
    notes: Optional[str] = None
    assignments: List[ShiftAssignmentResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @field_validator("start_time", "end_time", "created_at", "updated_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]


class ShiftAnalyticsSummary(BaseModel):
    """Operational summary of scheduled/active/completed shifts and coverage."""

    scheduled_count: int
    active_count: int
    completed_count: int
    cancelled_count: int
    total_assigned_slots: int
    total_required_slots: int
    coverage_pct: float
    checked_in_active_count: int
    missed_check_in_count: int
    utilization_pct: float
    drivers_on_break_count: int
    timestamp: datetime


class DriverOperationalProfileUpdate(BaseModel):
    """Update a driver's operational employment status and qualifications."""

    employment_status: Optional[EmploymentStatus] = None
    qualifications: Optional[List[str]] = None
    home_base: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)


class DriverAvailabilityResponse(BaseModel):
    """Transparent 6-layer operational availability state for a driver."""

    driver_id: str
    full_name: str
    employee_code: str
    employment_status: str
    duty_status: str
    shift_status_detail: str
    device_status: str
    monitoring_status: str
    safety_review_status: str
    available_for_dispatch: bool
    requires_safety_review: bool
    assigned_device_id: Optional[str] = None
    active_session_id: Optional[str] = None
    active_shift_id: Optional[str] = None
    active_shift_name: Optional[str] = None
    on_scheduled_break: bool = False
    last_shift_ended_at: Optional[datetime] = None
    rest_minutes_since_last_shift: Optional[int] = None
    rest_compliant: bool = True
    unresolved_alert_count: int = 0
    unresolved_high_priority_alerts: int = 0
    latest_monitoring_timestamp: Optional[datetime] = None
    monitoring_fresh: bool = False
    qualifications: List[str] = Field(default_factory=list)
    notes: List[str] = Field(default_factory=list)
    policy_label: str

    @field_validator("last_shift_ended_at", "latest_monitoring_timestamp", mode="after")
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class DispatchPolicyResponse(BaseModel):
    """Active prototype operational dispatch policy and rule weights."""

    policy_label: str
    min_rest_between_shifts_minutes: int
    max_shift_duration_minutes: int
    check_in_grace_minutes: int
    block_on_insufficient_rest: bool
    monitoring_freshness_window_sec: int
    device_disconnected_penalizes_only_readiness: bool
    require_manager_safety_review_ack: bool
    scoring_weights: Dict[str, float]


class DispatchRequestCreate(BaseModel):
    """Create a route/assignment dispatch request needing driver staffing."""

    request_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    route_description: str = Field(default="", max_length=2000)
    vehicle_id: Optional[str] = Field(default=None, max_length=64)
    required_qualification: Optional[str] = Field(default=None, max_length=64)
    scheduled_start: datetime
    scheduled_end: datetime
    priority: DispatchPriority = DispatchPriority.NORMAL
    created_by: str = Field(default="fleet_manager", max_length=96)
    idempotency_key: Optional[str] = Field(default=None, max_length=96)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("scheduled_start", "scheduled_end", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]

    @model_validator(mode="after")
    def _validate_window(self) -> "DispatchRequestCreate":
        if self.scheduled_end <= self.scheduled_start:
            raise ValueError("scheduled_end must be strictly after scheduled_start")
        return self


class DispatchRequestResponse(BaseModel):
    """Serialized dispatch request record."""

    model_config = ConfigDict(from_attributes=True)

    request_id: str
    title: str
    route_description: str
    vehicle_id: Optional[str] = None
    required_qualification: Optional[str] = None
    scheduled_start: datetime
    scheduled_end: datetime
    priority: str
    status: str
    assigned_driver_id: Optional[str] = None
    assigned_at: Optional[datetime] = None
    created_by: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @field_validator(
        "scheduled_start", "scheduled_end", "assigned_at", "created_at", "updated_at", mode="after"
    )
    @classmethod
    def _norm_dt(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _utc_dt(v)


class DispatchFactorScore(BaseModel):
    """Individual transparent rule-based scoring component."""

    factor_name: str
    weight: float
    raw_score_0_to_1: float
    weighted_points: float
    rationale: str


class DispatchCandidateRecommendation(BaseModel):
    """Explainable recommendation or exclusion entry for a candidate driver."""

    driver_id: str
    full_name: str
    employee_code: str
    eligible: bool
    rank: Optional[int] = None
    total_score: float
    recommended: bool
    requires_safety_review: bool
    exclusion_reasons: List[str] = Field(default_factory=list)
    attention_flags: List[str] = Field(default_factory=list)
    explanation_summary: str
    factor_scores: List[DispatchFactorScore] = Field(default_factory=list)
    availability: DriverAvailabilityResponse


class DispatchRecommendationResponse(BaseModel):
    """Ranked list of eligible candidates + excluded drivers for a dispatch request."""

    request: DispatchRequestResponse
    policy: DispatchPolicyResponse
    generated_at: datetime
    eligible_count: int
    excluded_count: int
    candidates: List[DispatchCandidateRecommendation]


class DispatchConfirmRequest(BaseModel):
    """Manager confirmation (or reasoned override) assigning a driver to a dispatch request."""

    driver_id: str = Field(..., min_length=1, max_length=64)
    actor_id: str = Field(..., min_length=1, max_length=96)
    override: bool = False
    override_reason: Optional[str] = Field(default=None, max_length=1000)
    safety_review_acknowledged: bool = False
    idempotency_key: Optional[str] = Field(default=None, max_length=96)


class DispatchAssignmentResponse(BaseModel):
    """Serialized manager dispatch decision and explanation snapshot."""

    model_config = ConfigDict(from_attributes=True)

    dispatch_assignment_id: str
    request_id: str
    driver_id: str
    driver_name: Optional[str] = None
    request_title: Optional[str] = None
    decision_type: str
    status: str
    recommended_rank: Optional[int] = None
    recommendation_score: Optional[float] = None
    was_top_recommendation: bool
    override_reason: Optional[str] = None
    safety_review_acknowledged: bool
    explanation_summary: str
    factor_breakdown: Dict[str, Any] = Field(default_factory=dict)
    decided_by: str
    decided_at: datetime
    created_at: datetime

    @field_validator("decided_at", "created_at", mode="after")
    @classmethod
    def _norm_dt(cls, v: datetime) -> datetime:
        return _utc_dt(v)  # type: ignore[return-value]


class DispatchAnalyticsSummary(BaseModel):
    """Operational dispatch & fleet readiness KPIs."""

    open_requests_count: int
    assigned_requests_count: int
    completed_requests_count: int
    total_confirmations: int
    override_count: int
    override_rate_pct: float
    available_drivers_count: int
    pending_safety_reviews_count: int
    timestamp: datetime
