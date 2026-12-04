"""Configuration loading and validation for DriveAlert Module 7 decision engine."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import yaml


@dataclass
class QualityGateConfig:
    """Signal quality and freshness gating thresholds."""

    min_face_detection_pct: float = 70.0
    min_valid_rr_count: int = 20
    min_ecg_coverage_pct: float = 70.0
    max_ecg_rejected_rr_ratio: float = 0.40
    max_prediction_age_sec: float = 15.0
    allow_limited_single_modality: bool = True
    require_valid_features: bool = True


@dataclass
class FusionConfig:
    """Explainable evidence weighting and late-fusion combination settings."""

    degraded_modality_weight: float = 0.65
    vision_late_fusion_weight: float = 0.55
    ecg_late_fusion_weight: float = 0.45
    concordance_boost: float = 0.05


@dataclass
class TemporalFilterConfig:
    """Time-aware smoothing, hysteresis, and consecutive-window persistence settings."""

    ema_alpha: float = 0.45
    suspect_prob_threshold: float = 0.50
    high_prob_threshold: float = 0.70
    recovery_prob_threshold: float = 0.40
    suspect_margin_threshold: float = 0.0
    high_margin_threshold: float = 0.50
    recovery_margin_threshold: float = -0.25
    min_consecutive_suspect: int = 2
    min_consecutive_high: int = 3
    min_consecutive_recovery: int = 2
    max_gap_sec: float = 35.0
    duplicate_timestamp_eps_sec: float = 1e-6


@dataclass
class AlertManagerConfig:
    """Alert cooldown, escalation, and system-failure notification limits."""

    cooldown_sec: float = 60.0
    escalation_consecutive_high: int = 3
    escalation_age_sec: float = 20.0
    system_alert_after_failures: int = 2
    auto_resolve_on_recovery: bool = True


@dataclass
class EventLoggingConfig:
    """JSONL structured decision & alert audit logging configuration."""

    enabled: bool = True
    output_jsonl_path: Optional[str] = "results/predictions/module7_events.jsonl"
    log_insufficient_events: bool = True
    session_prefix: str = "drivealert-m7"


@dataclass
class DecisionConfig:
    """Top-level Module 7 decision engine configuration."""

    quality_gate: QualityGateConfig = field(default_factory=QualityGateConfig)
    fusion: FusionConfig = field(default_factory=FusionConfig)
    temporal_filter: TemporalFilterConfig = field(default_factory=TemporalFilterConfig)
    alert_manager: AlertManagerConfig = field(default_factory=AlertManagerConfig)
    logging: EventLoggingConfig = field(default_factory=EventLoggingConfig)


def validate_decision_config(cfg: DecisionConfig) -> DecisionConfig:
    """Validate thresholds and temporal invariants cleanly."""
    q = cfg.quality_gate
    if not (0.0 <= q.min_face_detection_pct <= 100.0):
        raise ValueError("min_face_detection_pct must be in [0, 100].")
    if q.min_valid_rr_count < 1:
        raise ValueError("min_valid_rr_count must be >= 1.")
    if q.max_prediction_age_sec <= 0.0:
        raise ValueError("max_prediction_age_sec must be positive.")

    f = cfg.fusion
    if not (0.0 < f.degraded_modality_weight <= 1.0):
        raise ValueError("degraded_modality_weight must be in (0, 1].")
    if f.vision_late_fusion_weight < 0.0 or f.ecg_late_fusion_weight < 0.0:
        raise ValueError("late fusion weights must be >= 0.")
    if (f.vision_late_fusion_weight + f.ecg_late_fusion_weight) <= 0.0:
        raise ValueError("Sum of vision_late_fusion_weight and ecg_late_fusion_weight must be > 0.")

    t = cfg.temporal_filter
    if not (0.0 < t.ema_alpha <= 1.0):
        raise ValueError("ema_alpha must be in (0, 1].")
    if not (0.0 <= t.recovery_prob_threshold <= t.suspect_prob_threshold <= t.high_prob_threshold <= 1.0):
        raise ValueError(
            "Probability hysteresis invariant violated: "
            "0 <= recovery_prob_threshold <= suspect_prob_threshold <= high_prob_threshold <= 1."
        )
    if not (t.recovery_margin_threshold <= t.suspect_margin_threshold <= t.high_margin_threshold):
        raise ValueError(
            "Margin hysteresis invariant violated: "
            "recovery_margin_threshold <= suspect_margin_threshold <= high_margin_threshold."
        )
    if t.min_consecutive_suspect < 1 or t.min_consecutive_high < 1 or t.min_consecutive_recovery < 1:
        raise ValueError("Consecutive persistence thresholds must be >= 1.")
    if t.max_gap_sec <= 0.0:
        raise ValueError("max_gap_sec must be positive.")

    a = cfg.alert_manager
    if a.cooldown_sec < 0.0 or a.escalation_age_sec < 0.0:
        raise ValueError("cooldown_sec and escalation_age_sec must be >= 0.")
    if a.escalation_consecutive_high < 1 or a.system_alert_after_failures < 1:
        raise ValueError("escalation_consecutive_high and system_alert_after_failures must be >= 1.")
    return cfg


def load_decision_config(config_path: Union[str, Path] = "configs/decision.yaml") -> DecisionConfig:
    """Load and validate Module 7 decision engine configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Decision config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    qg = raw.get("quality_gate", {})
    fu = raw.get("fusion", {})
    tf = raw.get("temporal_filter", {})
    am = raw.get("alert_manager", {})
    lg = raw.get("logging", {})

    cfg = DecisionConfig(
        quality_gate=QualityGateConfig(
            min_face_detection_pct=float(qg.get("min_face_detection_pct", 70.0)),
            min_valid_rr_count=int(qg.get("min_valid_rr_count", 20)),
            min_ecg_coverage_pct=float(qg.get("min_ecg_coverage_pct", 70.0)),
            max_ecg_rejected_rr_ratio=float(qg.get("max_ecg_rejected_rr_ratio", 0.40)),
            max_prediction_age_sec=float(qg.get("max_prediction_age_sec", 15.0)),
            allow_limited_single_modality=bool(qg.get("allow_limited_single_modality", True)),
            require_valid_features=bool(qg.get("require_valid_features", True)),
        ),
        fusion=FusionConfig(
            degraded_modality_weight=float(fu.get("degraded_modality_weight", 0.65)),
            vision_late_fusion_weight=float(fu.get("vision_late_fusion_weight", 0.55)),
            ecg_late_fusion_weight=float(fu.get("ecg_late_fusion_weight", 0.45)),
            concordance_boost=float(fu.get("concordance_boost", 0.05)),
        ),
        temporal_filter=TemporalFilterConfig(
            ema_alpha=float(tf.get("ema_alpha", 0.45)),
            suspect_prob_threshold=float(tf.get("suspect_prob_threshold", 0.50)),
            high_prob_threshold=float(tf.get("high_prob_threshold", 0.70)),
            recovery_prob_threshold=float(tf.get("recovery_prob_threshold", 0.40)),
            suspect_margin_threshold=float(tf.get("suspect_margin_threshold", 0.0)),
            high_margin_threshold=float(tf.get("high_margin_threshold", 0.50)),
            recovery_margin_threshold=float(tf.get("recovery_margin_threshold", -0.25)),
            min_consecutive_suspect=int(tf.get("min_consecutive_suspect", 2)),
            min_consecutive_high=int(tf.get("min_consecutive_high", 3)),
            min_consecutive_recovery=int(tf.get("min_consecutive_recovery", 2)),
            max_gap_sec=float(tf.get("max_gap_sec", 35.0)),
            duplicate_timestamp_eps_sec=float(tf.get("duplicate_timestamp_eps_sec", 1e-6)),
        ),
        alert_manager=AlertManagerConfig(
            cooldown_sec=float(am.get("cooldown_sec", 60.0)),
            escalation_consecutive_high=int(am.get("escalation_consecutive_high", 3)),
            escalation_age_sec=float(am.get("escalation_age_sec", 20.0)),
            system_alert_after_failures=int(am.get("system_alert_after_failures", 2)),
            auto_resolve_on_recovery=bool(am.get("auto_resolve_on_recovery", True)),
        ),
        logging=EventLoggingConfig(
            enabled=bool(lg.get("enabled", True)),
            output_jsonl_path=lg.get("output_jsonl_path", "results/predictions/module7_events.jsonl"),
            log_insufficient_events=bool(lg.get("log_insufficient_events", True)),
            session_prefix=str(lg.get("session_prefix", "drivealert-m7")),
        ),
    )
    return validate_decision_config(cfg)
