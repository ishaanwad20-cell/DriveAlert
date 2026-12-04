"""DriveAlert Module 7: Multimodal fusion, fatigue decision engine, and alert management."""

from src.decision.alert_manager import AlertManager
from src.decision.config import (
    AlertManagerConfig,
    DecisionConfig,
    EventLoggingConfig,
    FusionConfig,
    QualityGateConfig,
    TemporalFilterConfig,
    load_decision_config,
    validate_decision_config,
)
from src.decision.engine import DecisionEventCallback, FatigueDecisionEngine
from src.decision.event_logger import DecisionEventLogger
from src.decision.fusion import EvidenceFusion
from src.decision.quality_gate import QualityGate
from src.decision.temporal_filter import TemporalFilter
from src.decision.types import (
    AcknowledgementStatus,
    AlertLevel,
    AlertRecord,
    DecisionEvent,
    DecisionState,
    FusedEvidence,
    HardwareAlertCue,
    QualityAssessment,
    TemporalEvaluation,
)

__all__ = [
    "AcknowledgementStatus",
    "AlertLevel",
    "AlertManager",
    "AlertManagerConfig",
    "AlertRecord",
    "DecisionConfig",
    "DecisionEvent",
    "DecisionEventCallback",
    "DecisionEventLogger",
    "DecisionState",
    "EventLoggingConfig",
    "EvidenceFusion",
    "FatigueDecisionEngine",
    "FusedEvidence",
    "FusionConfig",
    "HardwareAlertCue",
    "QualityAssessment",
    "QualityGate",
    "QualityGateConfig",
    "TemporalEvaluation",
    "TemporalFilter",
    "TemporalFilterConfig",
    "load_decision_config",
    "validate_decision_config",
]
