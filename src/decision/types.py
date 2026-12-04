"""Typed states, evidence contracts, and alert payloads for Module 7 decision engine."""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from typing import Any, Dict, List, Optional


class DecisionState(str, Enum):
    """Interpretable monitoring and review states emitted by Module 7."""

    NORMAL_MONITORING = "NORMAL_MONITORING"
    LIMITED_MONITORING = "LIMITED_MONITORING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    SENSOR_UNAVAILABLE = "SENSOR_UNAVAILABLE"
    FATIGUE_SUSPECTED = "FATIGUE_SUSPECTED"
    HIGH_PRIORITY_REVIEW = "HIGH_PRIORITY_REVIEW"


class AlertLevel(str, Enum):
    """Decoupled alert severity hierarchy consumed by downstream human/Module 8 interfaces."""

    INFO = "INFO"
    WARNING = "WARNING"
    HIGH_PRIORITY = "HIGH_PRIORITY"
    SYSTEM = "SYSTEM"


class AcknowledgementStatus(str, Enum):
    """Lifecycle status of a raised or resolved alert."""

    UNACKNOWLEDGED = "UNACKNOWLEDGED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


@dataclass(frozen=True)
class QualityAssessment:
    """Result of Module 7 input validation, freshness, and sensor quality checks."""

    accepted: bool
    stale: bool
    out_of_order: bool
    duplicate: bool
    vision_usable: bool
    ecg_usable: bool
    vision_health: str
    ecg_health: str
    system_issue_type: Optional[str] = None  # "SENSOR_UNAVAILABLE" or "INSUFFICIENT_DATA"
    reasons: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class FusedEvidence:
    """Explainable multimodal evidence preserving KSS/PVT distinction and score types."""

    task: str                        # "kss_binary" or "pvt_lapse"
    model_id: str
    evidence_available: bool
    evidence_kind: str               # "calibrated_probability", "uncalibrated_decision_margin", or "none"
    fused_probability: Optional[float]
    fused_margin: Optional[float]
    contributing_modalities: List[str]
    unavailable_modalities: List[str]
    degraded_modalities: List[str]
    modality_agreement: str          # "single_model", "concordant_positive", "concordant_negative", "divergent", "single_modality_only", "unavailable"
    explanation: str
    per_modality_scores: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TemporalEvaluation:
    """Snapshot produced by timestamp-aware persistence, hysteresis, and EMA filtering."""

    smoothed_probability: Optional[float]
    smoothed_margin: Optional[float]
    consecutive_suspect: int
    consecutive_high: int
    consecutive_recovery: int
    consecutive_system_failures: int
    time_in_current_state_sec: float
    gap_reset_triggered: bool
    state_changed: bool


@dataclass
class AlertRecord:
    """Structured alert lifecycle entry independent of physical buzzer/vibration hardware."""

    alert_id: str
    session_id: str
    created_at_iso: str
    updated_at_iso: str
    monotonic_sec: float
    level: AlertLevel
    decision_state: DecisionState
    reason: str
    contributing_modalities: List[str]
    acknowledgement_status: AcknowledgementStatus = AcknowledgementStatus.UNACKNOWLEDGED
    acknowledged_by: Optional[str] = None
    acknowledged_at_iso: Optional[str] = None
    escalated_from: Optional[str] = None
    resolved_at_iso: Optional[str] = None
    occurrence_count: int = 1
    suppressed_duplicates: int = 0


@dataclass(frozen=True)
class HardwareAlertCue:
    """Hardware-agnostic interface exported for future Module 8 ESP32/OLED/buzzer/haptic integration."""

    alert_id: Optional[str]
    alert_level: str
    decision_state: str
    should_notify_driver: bool
    requires_acknowledgement: bool
    oled_headline: str
    oled_detail: str
    audio_cue_code: str        # e.g., "NONE", "SOFT_CHIME", "DOUBLE_CHIME", "SYSTEM_BEEP" (symbolic only)
    haptic_cue_code: str       # e.g., "NONE", "GENTLE_PULSE", "PERSISTENT_PULSE" (symbolic only)
    is_experimental: bool = True


@dataclass
class DecisionEvent:
    """Complete immutable-like structured decision record emitted per processed Module 6 window."""

    event_id: str
    session_id: str
    timestamp: str
    monotonic_sec: float
    window_id: str
    window_index: int
    decision_state: DecisionState
    alert_level: AlertLevel
    explanation: str
    contributing_modalities: List[str]
    signal_quality: Dict[str, Any]
    model_outputs: Dict[str, Any]
    fused_evidence: FusedEvidence
    temporal: TemporalEvaluation
    active_alert: Optional[AlertRecord]
    hardware_cue: HardwareAlertCue
    acknowledgement_status: AcknowledgementStatus
    suppressed_alert_by_cooldown: bool = False
    is_experimental: bool = True
    disclaimer: str = (
        "Experimental prototype monitoring decision only; NOT medical-grade or validated "
        "for real-world automotive driving safety. Does not determine fitness to drive."
    )

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to JSON-compatible dictionary."""
        payload = asdict(self)
        payload["decision_state"] = self.decision_state.value
        payload["alert_level"] = self.alert_level.value
        payload["acknowledgement_status"] = self.acknowledgement_status.value
        if self.active_alert is not None:
            payload["active_alert"]["level"] = self.active_alert.level.value
            payload["active_alert"]["decision_state"] = self.active_alert.decision_state.value
            payload["active_alert"]["acknowledgement_status"] = (
                self.active_alert.acknowledgement_status.value
            )
        return payload

    def to_json(self) -> str:
        """Serialize to formatted JSON string."""
        return json.dumps(self.to_dict(), indent=2)
