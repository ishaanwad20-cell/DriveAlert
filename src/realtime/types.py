"""Typed data contracts and explicit states for Module 6 real-time processing."""

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class PipelineStatus(str, Enum):
    """Explicit processing lifecycle state emitted at each real-time cycle."""

    WARMING_UP = "WARMING_UP"
    PROCESSING = "PROCESSING"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    SENSOR_UNAVAILABLE = "SENSOR_UNAVAILABLE"
    INFERENCE_ERROR = "INFERENCE_ERROR"
    PREDICTION_READY = "PREDICTION_READY"


class SensorHealthStatus(str, Enum):
    """Stream connectivity and signal quality indicator."""

    GOOD = "GOOD"
    DEGRADED = "DEGRADED"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class VisionObservation:
    """Single timestamped behavioral observation produced by Module 2."""

    monotonic_sec: float
    wall_time_iso: str
    frame_index: int
    fps: float
    face_detected: bool
    avg_ear: Optional[float]
    mar: Optional[float]
    blink_detected_this_frame: bool
    prolonged_closure: bool
    yawn_detected_this_frame: bool
    pose_valid: bool
    pose_pitch: Optional[float]
    pose_yaw: Optional[float]
    pose_roll: Optional[float]
    blink_count_total: int = 0
    yawn_count_total: int = 0
    rolling_perclos_pct: float = 0.0
    rolling_blink_rate_bpm: float = 0.0
    face_count_raw: int = 1
    clahe_used: bool = False


@dataclass(frozen=True)
class ECGSampleBlock:
    """Timestamped batch of raw ECG voltage samples pushed by an ECG adapter."""

    timestamps_monotonic_sec: Any  # 1D float64 numpy array
    values: Any                    # 1D float64 numpy array
    wall_time_iso: str
    sampling_rate_hz_nominal: float
    saturated_fraction: float = 0.0
    flatline_flag: bool = False
    source_name: str = "unknown"


@dataclass
class StreamStatus:
    """Current live status of one sensor worker thread."""

    enabled: bool
    connected: bool
    health: SensorHealthStatus
    last_monotonic_sec: Optional[float] = None
    last_wall_time_iso: Optional[str] = None
    sample_or_frame_count: int = 0
    measured_rate_hz: float = 0.0
    last_error: Optional[str] = None


@dataclass
class SynchronizedWindow:
    """Verified 60-second multimodal feature window constructed from rolling buffers."""

    window_id: str
    window_index: int
    window_start_monotonic_sec: float
    window_end_monotonic_sec: float
    window_start_iso: str
    window_end_iso: str
    window_duration_sec: float

    # Modality readiness & coverage telemetry
    vision_available: bool
    ecg_available: bool
    vision_quality_ok: bool
    ecg_quality_ok: bool
    vision_status: SensorHealthStatus
    ecg_status: SensorHealthStatus

    # Counts & quality metrics (also feed Module 7 / Module 5.4 DecisionPolicy)
    vision_observation_count: int
    vision_detected_count: int
    face_detection_pct: float
    ecg_sample_count: int
    ecg_effective_fs_hz: Optional[float]
    ecg_coverage_pct: float
    valid_rr_count: int
    rejected_rr_count: int
    ecg_saturated_pct: float = 0.0
    ecg_flatline: bool = False

    # Validated features matching configs/ml.yaml definitions (never fabricated)
    vision_features: Optional[Dict[str, float]] = None
    ecg_features: Optional[Dict[str, float]] = None
    missing_features: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)


@dataclass
class RealtimePredictionOutput:
    """Structured real-time prediction payload cleanly separating prediction from policy."""

    timestamp: str
    monotonic_sec: float
    window_id: str
    window_index: int
    window_duration_sec: float
    status: PipelineStatus
    model_id: str
    model_version: str
    prediction: Dict[str, Any]
    modalities: Dict[str, Any]
    quality: Dict[str, Any]
    features: Dict[str, float]
    processing: Dict[str, Any]
    reasons: List[str] = field(default_factory=list)
    disclaimer: str = (
        "Experimental DROZY-trained proxy output; not a validated driver-fatigue or medical monitor."
    )

    def to_dict(self) -> Dict[str, Any]:
        """Return JSON-serializable structured dictionary."""
        payload = asdict(self)
        payload["status"] = self.status.value
        return payload

    def to_json(self) -> str:
        """Serialize payload to JSON string."""
        return json.dumps(self.to_dict(), indent=2)
