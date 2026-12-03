"""Configuration loading and validation for the computer vision module."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Union

import yaml

DEFAULT_RIGHT_EYE_INDICES = [33, 160, 158, 133, 153, 144]
DEFAULT_LEFT_EYE_INDICES = [362, 385, 387, 263, 373, 380]
DEFAULT_MOUTH_INDICES = [78, 82, 13, 312, 308, 317, 14, 87]


@dataclass
class CameraConfig:
    """Webcam capture configuration."""

    index: int = 0
    backend: str = "auto"
    width: int = 1280
    height: int = 720
    fps: int = 30
    flip_horizontal: bool = True


@dataclass
class DetectorConfig:
    """Facial landmark detector configuration."""

    model_path: str = "models/face_landmarker.task"
    num_faces: int = 1
    min_face_detection_confidence: float = 0.5
    min_face_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5


@dataclass
class EARConfig:
    """Eye Aspect Ratio configuration."""

    threshold: float = 0.23
    right_eye_indices: List[int] = field(
        default_factory=lambda: list(DEFAULT_RIGHT_EYE_INDICES)
    )
    left_eye_indices: List[int] = field(
        default_factory=lambda: list(DEFAULT_LEFT_EYE_INDICES)
    )


@dataclass
class MARConfig:
    """Mouth Aspect Ratio and yawn indicator configuration."""

    threshold: float = 0.60
    yawn_min_duration_sec: float = 1.2
    mouth_indices: List[int] = field(
        default_factory=lambda: list(DEFAULT_MOUTH_INDICES)
    )


@dataclass
class BlinkConfig:
    """Blink detector configuration."""

    ear_threshold: float = 0.23
    min_closed_frames: int = 2
    rate_window_sec: float = 60.0
    min_rate_elapsed_sec: float = 3.0
    low_rate_warning_bpm: float = 6.0
    high_rate_warning_bpm: float = 35.0
    prolonged_closure_sec: float = 0.8


@dataclass
class PERCLOSConfig:
    """PERCLOS calculation configuration."""

    window_sec: float = 60.0
    ear_threshold: float = 0.23
    warning_threshold_pct: float = 15.0


@dataclass
class HeadPoseConfig:
    """Head-pose estimation configuration."""

    pitch_warning_deg: float = 20.0
    yaw_warning_deg: float = 25.0
    roll_warning_deg: float = 20.0
    min_landmark_spread_px: float = 20.0
    smoothing_alpha: float = 0.35


@dataclass
class DisplayConfig:
    """OpenCV visualization settings."""

    window_name: str = "DriveAlert - Computer Vision Monitor"
    show_bounding_box: bool = True
    show_all_landmarks: bool = False
    show_eye_landmarks: bool = True
    show_mouth_landmarks: bool = True
    show_head_pose_axes: bool = True
    show_metrics_panel: bool = True
    panel_opacity: float = 0.65


@dataclass
class VisionConfig:
    """Top-level configuration container for DriveAlert Module 2."""

    camera: CameraConfig = field(default_factory=CameraConfig)
    detector: DetectorConfig = field(default_factory=DetectorConfig)
    ear: EARConfig = field(default_factory=EARConfig)
    mar: MARConfig = field(default_factory=MARConfig)
    blink: BlinkConfig = field(default_factory=BlinkConfig)
    perclos: PERCLOSConfig = field(default_factory=PERCLOSConfig)
    head_pose: HeadPoseConfig = field(default_factory=HeadPoseConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)


def _merge_dataclass(cls: Any, data: Dict[str, Any]) -> Any:
    """Instantiate a dataclass using only known fields from a config mapping."""
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping for {cls.__name__}, got {type(data).__name__}")
    valid_keys = set(cls.__dataclass_fields__.keys())
    filtered = {k: v for k, v in data.items() if k in valid_keys}
    return cls(**filtered)


def validate_vision_config(config: VisionConfig) -> VisionConfig:
    """Validate configuration parameter bounds and structural invariants."""
    if config.camera.index < 0:
        raise ValueError("camera.index must be >= 0")
    if config.camera.width <= 0 or config.camera.height <= 0:
        raise ValueError("camera.width and camera.height must be positive")
    if config.camera.fps <= 0:
        raise ValueError("camera.fps must be positive")
    if not (0.0 < config.ear.threshold < 1.0):
        raise ValueError("ear.threshold must be between 0 and 1")
    if len(config.ear.left_eye_indices) != 6 or len(config.ear.right_eye_indices) != 6:
        raise ValueError("EAR eye index lists must each contain exactly 6 landmark indices")
    if config.mar.threshold <= 0.0:
        raise ValueError("mar.threshold must be positive")
    if config.mar.yawn_min_duration_sec < 0.0:
        raise ValueError("mar.yawn_min_duration_sec must be >= 0")
    if len(config.mar.mouth_indices) not in (6, 8):
        raise ValueError("mar.mouth_indices must contain 6 or 8 landmark indices")
    if not (0.0 < config.blink.ear_threshold < 1.0):
        raise ValueError("blink.ear_threshold must be between 0 and 1")
    if config.blink.min_closed_frames < 1:
        raise ValueError("blink.min_closed_frames must be >= 1")
    if config.blink.rate_window_sec <= 0.0:
        raise ValueError("blink.rate_window_sec must be positive")
    if config.perclos.window_sec <= 0.0:
        raise ValueError("perclos.window_sec must be positive")
    if not (0.0 < config.perclos.ear_threshold < 1.0):
        raise ValueError("perclos.ear_threshold must be between 0 and 1")
    if not (0.0 < config.head_pose.smoothing_alpha <= 1.0):
        raise ValueError("head_pose.smoothing_alpha must be in (0, 1]")
    if not (0.0 <= config.display.panel_opacity <= 1.0):
        raise ValueError("display.panel_opacity must be in [0, 1]")
    return config


def load_vision_config(config_path: Union[str, Path] = "configs/vision.yaml") -> VisionConfig:
    """Load and validate vision module configuration from a YAML file."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Vision configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    if not isinstance(raw, dict):
        raise ValueError(f"Invalid YAML root structure in {path}; expected mapping.")

    config = VisionConfig(
        camera=_merge_dataclass(CameraConfig, raw.get("camera", {})),
        detector=_merge_dataclass(DetectorConfig, raw.get("detector", {})),
        ear=_merge_dataclass(EARConfig, raw.get("ear", {})),
        mar=_merge_dataclass(MARConfig, raw.get("mar", {})),
        blink=_merge_dataclass(BlinkConfig, raw.get("blink", {})),
        perclos=_merge_dataclass(PERCLOSConfig, raw.get("perclos", {})),
        head_pose=_merge_dataclass(HeadPoseConfig, raw.get("head_pose", {})),
        display=_merge_dataclass(DisplayConfig, raw.get("display", {})),
    )
    return validate_vision_config(config)
