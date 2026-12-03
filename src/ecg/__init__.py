"""DriveAlert Module 3: ECG acquisition, preprocessing, R-peak detection, and HRV metrics."""

from src.ecg.config import ECGConfig, load_ecg_config
from src.ecg.hrv import (
    HRVMetrics,
    WindowedHRVResult,
    compute_hrv_metrics,
    compute_windowed_hrv,
    filter_rr_intervals,
)
from src.ecg.loader import ECGRecording, load_csv_ecg, load_edf_ecg
from src.ecg.pipeline import ECGAnalysisResult, ECGProcessor
from src.ecg.preprocessing import preprocess_ecg
from src.ecg.r_peak_detector import RPeakResult, detect_r_peaks

__all__ = [
    "ECGAnalysisResult",
    "ECGConfig",
    "ECGProcessor",
    "ECGRecording",
    "HRVMetrics",
    "RPeakResult",
    "WindowedHRVResult",
    "compute_hrv_metrics",
    "compute_windowed_hrv",
    "detect_r_peaks",
    "filter_rr_intervals",
    "load_csv_ecg",
    "load_ecg_config",
    "load_edf_ecg",
    "preprocess_ecg",
]
