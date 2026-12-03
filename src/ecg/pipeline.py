"""End-to-end ECG processing pipeline for DriveAlert Module 3."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Union

import numpy as np

from src.ecg.config import ECGConfig, load_ecg_config
from src.ecg.hrv import (
    HRVMetrics,
    WindowedHRVResult,
    compute_hrv_metrics,
    compute_windowed_hrv,
)
from src.ecg.loader import ECGRecording, load_csv_ecg, load_edf_ecg
from src.ecg.preprocessing import preprocess_ecg
from src.ecg.r_peak_detector import RPeakResult, detect_r_peaks


@dataclass
class ECGAnalysisResult:
    """Complete output of running the ECG processing pipeline on a recording."""

    recording: ECGRecording
    filtered_signal: np.ndarray
    r_peaks: RPeakResult
    overall_hrv: HRVMetrics
    windowed_hrv: List[WindowedHRVResult]


class ECGProcessor:
    """Coordinates ECG signal conditioning, R-peak detection, and HRV calculation."""

    def __init__(self, config: Optional[ECGConfig] = None) -> None:
        self.config = config or load_ecg_config()

    def process_recording(self, recording: ECGRecording) -> ECGAnalysisResult:
        """Run preprocessing, R-peak detection, and overall/windowed HRV on an ECGRecording."""
        filtered = preprocess_ecg(
            recording.signal,
            sampling_rate_hz=recording.sampling_rate_hz,
            config=self.config.preprocessing,
        )
        r_peaks = detect_r_peaks(
            filtered,
            sampling_rate_hz=recording.sampling_rate_hz,
            config=self.config.r_peak,
        )
        overall_hrv = compute_hrv_metrics(
            r_peaks.rr_intervals_ms,
            config=self.config.hrv,
            min_rr_ms=self.config.r_peak.min_rr_ms,
            max_rr_ms=self.config.r_peak.max_rr_ms,
        )
        windowed_hrv = compute_windowed_hrv(
            r_peaks.peak_times_sec,
            total_duration_sec=recording.duration_sec,
            config=self.config.hrv,
            min_rr_ms=self.config.r_peak.min_rr_ms,
            max_rr_ms=self.config.r_peak.max_rr_ms,
        )
        return ECGAnalysisResult(
            recording=recording,
            filtered_signal=filtered,
            r_peaks=r_peaks,
            overall_hrv=overall_hrv,
            windowed_hrv=windowed_hrv,
        )

    def process_edf(
        self,
        edf_path: Union[str, Path],
        channel_name: Optional[str] = None,
    ) -> ECGAnalysisResult:
        """Load an EDF file and run the full ECG/HRV pipeline."""
        recording = load_edf_ecg(
            edf_path,
            channel_aliases=self.config.dataset.channel_aliases,
            channel_name=channel_name,
        )
        return self.process_recording(recording)

    def process_csv(
        self,
        csv_path: Union[str, Path],
        value_column: str = "ecg",
        sampling_rate_hz: Optional[float] = None,
        time_column: Optional[str] = None,
    ) -> ECGAnalysisResult:
        """Load a CSV ECG recording and run the full ECG/HRV pipeline."""
        recording = load_csv_ecg(
            csv_path,
            value_column=value_column,
            sampling_rate_hz=sampling_rate_hz,
            time_column=time_column,
        )
        return self.process_recording(recording)
