"""Configuration loading and validation for the ECG and HRV module."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml


@dataclass
class DatasetECGConfig:
    """Dataset path and EDF channel lookup settings."""

    drozy_root: str = "data/external/drozy/raw"
    channel_aliases: List[str] = field(
        default_factory=lambda: ["ECG", "EKG", "ECG1", "ECG2"]
    )
    expected_sampling_rate_hz: float = 512.0


@dataclass
class PreprocessingConfig:
    """ECG signal filtering and mains-hum removal settings."""

    remove_dc_offset: bool = True
    bandpass_low_hz: float = 0.5
    bandpass_high_hz: float = 40.0
    filter_order: int = 4
    notch_freq_hz: Optional[float] = 50.0
    notch_quality: float = 30.0


@dataclass
class RPeakConfig:
    """QRS detection and R-peak localization settings."""

    qrs_low_hz: float = 5.0
    qrs_high_hz: float = 18.0
    qrs_filter_order: int = 3
    integration_window_ms: float = 150.0
    min_rr_ms: float = 350.0
    max_rr_ms: float = 2000.0
    prominence_factor: float = 0.42
    adaptive_window_sec: float = 4.0
    search_radius_ms: float = 75.0


@dataclass
class HRVConfig:
    """RR-interval cleaning and time-domain HRV feature settings."""

    min_valid_rr_count: int = 5
    outlier_filter_enabled: bool = True
    rr_ectopic_deviation_pct: float = 25.0
    window_sec: float = 60.0
    step_sec: float = 10.0


@dataclass
class ECGConfig:
    """Top-level configuration container for DriveAlert Module 3."""

    dataset: DatasetECGConfig = field(default_factory=DatasetECGConfig)
    preprocessing: PreprocessingConfig = field(default_factory=PreprocessingConfig)
    r_peak: RPeakConfig = field(default_factory=RPeakConfig)
    hrv: HRVConfig = field(default_factory=HRVConfig)


def _merge_dataclass(cls: Any, data: Dict[str, Any]) -> Any:
    if not isinstance(data, dict):
        raise ValueError(f"Expected mapping for {cls.__name__}, got {type(data).__name__}")
    valid_keys = set(cls.__dataclass_fields__.keys())
    return cls(**{k: v for k, v in data.items() if k in valid_keys})


def validate_ecg_config(config: ECGConfig) -> ECGConfig:
    """Validate ECG preprocessing, R-peak, and HRV parameters."""
    p = config.preprocessing
    if p.bandpass_low_hz <= 0.0 or p.bandpass_high_hz <= p.bandpass_low_hz:
        raise ValueError("bandpass_high_hz must be > bandpass_low_hz > 0.")
    if p.filter_order < 1:
        raise ValueError("preprocessing.filter_order must be >= 1.")
    if p.notch_freq_hz is not None and p.notch_freq_hz <= 0.0:
        raise ValueError("preprocessing.notch_freq_hz must be positive or null.")
    if p.notch_quality <= 0.0:
        raise ValueError("preprocessing.notch_quality must be positive.")

    r = config.r_peak
    if r.qrs_low_hz <= 0.0 or r.qrs_high_hz <= r.qrs_low_hz:
        raise ValueError("qrs_high_hz must be > qrs_low_hz > 0.")
    if r.integration_window_ms <= 0.0:
        raise ValueError("r_peak.integration_window_ms must be positive.")
    if r.min_rr_ms <= 0.0 or r.max_rr_ms <= r.min_rr_ms:
        raise ValueError("r_peak.max_rr_ms must be > min_rr_ms > 0.")
    if not (0.0 < r.prominence_factor <= 2.0):
        raise ValueError("r_peak.prominence_factor must be in (0, 2].")
    if r.adaptive_window_sec <= 0.0:
        raise ValueError("r_peak.adaptive_window_sec must be positive.")
    if r.search_radius_ms < 0.0:
        raise ValueError("r_peak.search_radius_ms must be >= 0.")

    h = config.hrv
    if h.min_valid_rr_count < 2:
        raise ValueError("hrv.min_valid_rr_count must be >= 2.")
    if h.rr_ectopic_deviation_pct <= 0.0:
        raise ValueError("hrv.rr_ectopic_deviation_pct must be positive.")
    if h.window_sec <= 0.0 or h.step_sec <= 0.0:
        raise ValueError("hrv.window_sec and h.step_sec must be positive.")

    return config


def load_ecg_config(config_path: Union[str, Path] = "configs/ecg.yaml") -> ECGConfig:
    """Load and validate ECG module configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"ECG configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    if not isinstance(raw, dict):
        raise ValueError(f"Invalid YAML root structure in {path}; expected mapping.")

    config = ECGConfig(
        dataset=_merge_dataclass(DatasetECGConfig, raw.get("dataset", {})),
        preprocessing=_merge_dataclass(PreprocessingConfig, raw.get("preprocessing", {})),
        r_peak=_merge_dataclass(RPeakConfig, raw.get("r_peak", {})),
        hrv=_merge_dataclass(HRVConfig, raw.get("hrv", {})),
    )
    return validate_ecg_config(config)
