"""Configuration loading and validation for Module 6 real-time multimodal integration."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import yaml


@dataclass
class ReferencesConfig:
    """Paths to upstream module configurations consumed without duplication."""

    vision_config: str = "configs/vision.yaml"
    ecg_config: str = "configs/ecg.yaml"
    data_config: str = "configs/data.yaml"
    ml_config: str = "configs/ml.yaml"
    models_dir: str = "models/final"


@dataclass
class CameraRealtimeConfig:
    """Live camera or video replay acquisition settings."""

    enabled: bool = True
    source_mode: str = "webcam"
    index: int = 0
    backend: str = "auto"
    width: int = 1280
    height: int = 720
    fps: int = 30
    flip_horizontal: bool = True
    use_clahe_fallback: bool = True
    reconnect_interval_sec: float = 2.0
    max_consecutive_failures: int = 15
    queue_maxsize: int = 8


@dataclass
class SerialECGAdapterConfig:
    """Configurable serial ECG input adapter settings (no hardcoded COM ports)."""

    port: Optional[str] = None
    baud_rate: int = 115200
    packet_format: str = "value_per_line"
    channel: str = "ecg"
    timestamp_unit: str = "ms"
    read_timeout_sec: float = 0.5
    reconnect_interval_sec: float = 2.0
    adc_saturation_min: Optional[float] = None
    adc_saturation_max: Optional[float] = None
    flatline_std_epsilon: float = 1e-6


@dataclass
class ECGRealtimeConfig:
    """Live ECG acquisition and uniform processing settings."""

    enabled: bool = True
    source_mode: str = "replay"
    serial: SerialECGAdapterConfig = field(default_factory=SerialECGAdapterConfig)
    sampling_rate_hz: float = 512.0
    chunk_size_samples: int = 64
    edf_notch_resample_tol_hz: float = 2.0


@dataclass
class WindowingRealtimeConfig:
    """Rolling window and buffering parameters matching Module 4 training schema."""

    window_duration_sec: float = 60.0
    step_interval_sec: float = 10.0
    warmup_sec: float = 60.0
    vision_buffer_sec: float = 90.0
    ecg_buffer_sec: float = 90.0
    vision_max_entries: int = 4500
    ecg_max_samples: int = 90000


@dataclass
class QualityRealtimeConfig:
    """Quality and staleness limits separating valid inference from insufficient data."""

    min_face_present_pct: float = 70.0
    min_vision_observations: int = 10
    min_valid_rr_count: int = 20
    min_ecg_coverage_pct: float = 70.0
    max_vision_staleness_sec: float = 3.0
    max_ecg_staleness_sec: float = 3.0
    max_ecg_rejected_rr_ratio: float = 0.40


@dataclass
class InferenceRealtimeConfig:
    """Module 5.4 model selection and inference behavior."""

    models_dir: str = "models/final"
    model_id: str = "kss_multimodal_calibrated"
    verify_checksums: bool = True
    allow_missing_modality_fallback: bool = False


@dataclass
class ReplayRealtimeConfig:
    """Deterministic replay settings for recorded EDF/CSV ECG and video sources."""

    video_path: Optional[str] = None
    ecg_path: Optional[str] = None
    ecg_channel_name: Optional[str] = None
    ecg_csv_value_column: str = "ecg"
    ecg_csv_time_column: Optional[str] = None
    playback_speed: float = 1.0
    loop: bool = False


@dataclass
class DisplayRealtimeConfig:
    """Optional local OpenCV monitoring dashboard settings."""

    enabled: bool = True
    window_name: str = "DriveAlert Module 6 — Real-Time Multimodal Monitor"
    refresh_ms: int = 30
    ecg_trace_seconds: float = 6.0


@dataclass
class LoggingRealtimeConfig:
    """Structured telemetry logging settings."""

    level: str = "INFO"
    output_jsonl_path: Optional[str] = None


@dataclass
class RealtimeConfig:
    """Top-level Module 6 real-time configuration."""

    references: ReferencesConfig = field(default_factory=ReferencesConfig)
    camera: CameraRealtimeConfig = field(default_factory=CameraRealtimeConfig)
    ecg: ECGRealtimeConfig = field(default_factory=ECGRealtimeConfig)
    windowing: WindowingRealtimeConfig = field(default_factory=WindowingRealtimeConfig)
    quality: QualityRealtimeConfig = field(default_factory=QualityRealtimeConfig)
    inference: InferenceRealtimeConfig = field(default_factory=InferenceRealtimeConfig)
    replay: ReplayRealtimeConfig = field(default_factory=ReplayRealtimeConfig)
    display: DisplayRealtimeConfig = field(default_factory=DisplayRealtimeConfig)
    logging: LoggingRealtimeConfig = field(default_factory=LoggingRealtimeConfig)


def validate_realtime_config(cfg: RealtimeConfig) -> RealtimeConfig:
    """Validate real-time parameters and compatibility constraints."""
    w = cfg.windowing
    if w.window_duration_sec <= 0.0 or w.step_interval_sec <= 0.0 or w.warmup_sec < 0.0:
        raise ValueError("window_duration_sec and step_interval_sec must be positive; warmup_sec >= 0.")
    if w.vision_buffer_sec < w.window_duration_sec or w.ecg_buffer_sec < w.window_duration_sec:
        raise ValueError("Rolling buffer durations must be >= window_duration_sec.")
    if w.vision_max_entries < 10 or w.ecg_max_samples < 64:
        raise ValueError("Buffer max capacity values are too small.")

    if cfg.camera.source_mode not in {"webcam", "video_replay"}:
        raise ValueError(f"Unsupported camera.source_mode '{cfg.camera.source_mode}'.")
    if cfg.ecg.source_mode not in {"serial", "replay"}:
        raise ValueError(f"Unsupported ecg.source_mode '{cfg.ecg.source_mode}'.")
    if cfg.ecg.sampling_rate_hz <= 0.0:
        raise ValueError("ecg.sampling_rate_hz must be positive.")
    if cfg.ecg.serial.packet_format not in {"value_per_line", "timestamp_value_csv", "json_line"}:
        raise ValueError(f"Unsupported packet_format '{cfg.ecg.serial.packet_format}'.")
    if cfg.ecg.serial.timestamp_unit not in {"ms", "sec", "host"}:
        raise ValueError(f"Unsupported timestamp_unit '{cfg.ecg.serial.timestamp_unit}'.")
    if cfg.replay.playback_speed < 0.0:
        raise ValueError("replay.playback_speed must be >= 0.0.")

    q = cfg.quality
    if not (0.0 <= q.min_face_present_pct <= 100.0):
        raise ValueError("min_face_present_pct must be in [0, 100].")
    if q.min_valid_rr_count < 2:
        raise ValueError("min_valid_rr_count must be >= 2.")
    return cfg


def load_realtime_config(config_path: Union[str, Path] = "configs/realtime.yaml") -> RealtimeConfig:
    """Load and validate Module 6 configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Realtime config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    ref = raw.get("references", {})
    cam = raw.get("camera", {})
    ecg = raw.get("ecg", {})
    ser = ecg.get("serial", {})
    win = raw.get("windowing", {})
    qual = raw.get("quality", {})
    inf = raw.get("inference", {})
    rep = raw.get("replay", {})
    disp = raw.get("display", {})
    log = raw.get("logging", {})

    cfg = RealtimeConfig(
        references=ReferencesConfig(
            vision_config=str(ref.get("vision_config", "configs/vision.yaml")),
            ecg_config=str(ref.get("ecg_config", "configs/ecg.yaml")),
            data_config=str(ref.get("data_config", "configs/data.yaml")),
            ml_config=str(ref.get("ml_config", "configs/ml.yaml")),
            models_dir=str(ref.get("models_dir", "models/final")),
        ),
        camera=CameraRealtimeConfig(
            enabled=bool(cam.get("enabled", True)),
            source_mode=str(cam.get("source_mode", "webcam")),
            index=int(cam.get("index", 0)),
            backend=str(cam.get("backend", "auto")),
            width=int(cam.get("width", 1280)),
            height=int(cam.get("height", 720)),
            fps=int(cam.get("fps", 30)),
            flip_horizontal=bool(cam.get("flip_horizontal", True)),
            use_clahe_fallback=bool(cam.get("use_clahe_fallback", True)),
            reconnect_interval_sec=float(cam.get("reconnect_interval_sec", 2.0)),
            max_consecutive_failures=int(cam.get("max_consecutive_failures", 15)),
            queue_maxsize=int(cam.get("queue_maxsize", 8)),
        ),
        ecg=ECGRealtimeConfig(
            enabled=bool(ecg.get("enabled", True)),
            source_mode=str(ecg.get("source_mode", "replay")),
            serial=SerialECGAdapterConfig(
                port=ser.get("port"),
                baud_rate=int(ser.get("baud_rate", 115200)),
                packet_format=str(ser.get("packet_format", "value_per_line")),
                channel=str(ser.get("channel", "ecg")),
                timestamp_unit=str(ser.get("timestamp_unit", "ms")),
                read_timeout_sec=float(ser.get("read_timeout_sec", 0.5)),
                reconnect_interval_sec=float(ser.get("reconnect_interval_sec", 2.0)),
                adc_saturation_min=(
                    float(ser["adc_saturation_min"]) if ser.get("adc_saturation_min") is not None else None
                ),
                adc_saturation_max=(
                    float(ser["adc_saturation_max"]) if ser.get("adc_saturation_max") is not None else None
                ),
                flatline_std_epsilon=float(ser.get("flatline_std_epsilon", 1e-6)),
            ),
            sampling_rate_hz=float(ecg.get("sampling_rate_hz", 512.0)),
            chunk_size_samples=int(ecg.get("chunk_size_samples", 64)),
            edf_notch_resample_tol_hz=float(ecg.get("edf_notch_resample_tol_hz", 2.0)),
        ),
        windowing=WindowingRealtimeConfig(
            window_duration_sec=float(win.get("window_duration_sec", 60.0)),
            step_interval_sec=float(win.get("step_interval_sec", 10.0)),
            warmup_sec=float(win.get("warmup_sec", 60.0)),
            vision_buffer_sec=float(win.get("vision_buffer_sec", 90.0)),
            ecg_buffer_sec=float(win.get("ecg_buffer_sec", 90.0)),
            vision_max_entries=int(win.get("vision_max_entries", 4500)),
            ecg_max_samples=int(win.get("ecg_max_samples", 90000)),
        ),
        quality=QualityRealtimeConfig(
            min_face_present_pct=float(qual.get("min_face_present_pct", 70.0)),
            min_vision_observations=int(qual.get("min_vision_observations", 10)),
            min_valid_rr_count=int(qual.get("min_valid_rr_count", 20)),
            min_ecg_coverage_pct=float(qual.get("min_ecg_coverage_pct", 70.0)),
            max_vision_staleness_sec=float(qual.get("max_vision_staleness_sec", 3.0)),
            max_ecg_staleness_sec=float(qual.get("max_ecg_staleness_sec", 3.0)),
            max_ecg_rejected_rr_ratio=float(qual.get("max_ecg_rejected_rr_ratio", 0.40)),
        ),
        inference=InferenceRealtimeConfig(
            models_dir=str(inf.get("models_dir", "models/final")),
            model_id=str(inf.get("model_id", "kss_multimodal_calibrated")),
            verify_checksums=bool(inf.get("verify_checksums", True)),
            allow_missing_modality_fallback=bool(inf.get("allow_missing_modality_fallback", False)),
        ),
        replay=ReplayRealtimeConfig(
            video_path=rep.get("video_path"),
            ecg_path=rep.get("ecg_path"),
            ecg_channel_name=rep.get("ecg_channel_name"),
            ecg_csv_value_column=str(rep.get("ecg_csv_value_column", "ecg")),
            ecg_csv_time_column=rep.get("ecg_csv_time_column"),
            playback_speed=float(rep.get("playback_speed", 1.0)),
            loop=bool(rep.get("loop", False)),
        ),
        display=DisplayRealtimeConfig(
            enabled=bool(disp.get("enabled", True)),
            window_name=str(disp.get("window_name", "DriveAlert Module 6 — Real-Time Multimodal Monitor")),
            refresh_ms=int(disp.get("refresh_ms", 30)),
            ecg_trace_seconds=float(disp.get("ecg_trace_seconds", 6.0)),
        ),
        logging=LoggingRealtimeConfig(
            level=str(log.get("level", "INFO")),
            output_jsonl_path=log.get("output_jsonl_path"),
        ),
    )
    return validate_realtime_config(cfg)
