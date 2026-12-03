"""RR-interval cleaning and time-domain Heart Rate Variability (HRV) calculation."""

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple, Union

import numpy as np

from src.ecg.config import HRVConfig


@dataclass
class HRVMetrics:
    """Time-domain cardiac and HRV summary features."""

    valid: bool
    mean_hr_bpm: Optional[float]
    mean_rr_ms: Optional[float]
    sdnn_ms: Optional[float]
    rmssd_ms: Optional[float]
    pnn50_pct: Optional[float]
    nn50_count: int
    valid_rr_count: int
    rejected_rr_count: int
    reason: str = "OK"


@dataclass
class WindowedHRVResult:
    """HRV metrics evaluated on a single sliding time window."""

    start_sec: float
    end_sec: float
    metrics: HRVMetrics


def filter_rr_intervals(
    rr_intervals_ms: Union[np.ndarray, Sequence[float]],
    min_rr_ms: float = 300.0,
    max_rr_ms: float = 2000.0,
    outlier_filter_enabled: bool = True,
    max_deviation_pct: float = 25.0,
) -> Tuple[np.ndarray, int]:
    """Filter non-physiological RR intervals and optional ectopic/motion outliers.

    Returns (valid_rr_ms, rejected_count).
    """
    if rr_intervals_ms is None:
        return np.array([], dtype=np.float64), 0

    arr = np.asarray(rr_intervals_ms, dtype=np.float64)
    if arr.ndim != 1 or arr.size == 0:
        return np.array([], dtype=np.float64), 0

    finite_mask = np.isfinite(arr)
    phys_mask = finite_mask & (arr >= min_rr_ms) & (arr <= max_rr_ms)
    valid = arr[phys_mask]
    rejected = int(arr.size - valid.size)

    if outlier_filter_enabled and valid.size >= 3:
        median_rr = float(np.median(valid))
        if median_rr > 0.0:
            rel_dev = np.abs(valid - median_rr) / median_rr * 100.0
            inlier_mask = rel_dev <= max_deviation_pct
            rejected += int(valid.size - np.sum(inlier_mask))
            valid = valid[inlier_mask]

    return valid, rejected


def compute_hrv_metrics(
    rr_intervals_ms: Union[np.ndarray, Sequence[float]],
    config: Optional[HRVConfig] = None,
    min_rr_ms: float = 300.0,
    max_rr_ms: float = 2000.0,
) -> HRVMetrics:
    """Compute Mean HR, Mean RR, SDNN, RMSSD, NN50, and pNN50 from RR intervals (ms)."""
    cfg = config or HRVConfig()
    valid_rr, rejected = filter_rr_intervals(
        rr_intervals_ms,
        min_rr_ms=min_rr_ms,
        max_rr_ms=max_rr_ms,
        outlier_filter_enabled=cfg.outlier_filter_enabled,
        max_deviation_pct=cfg.rr_ectopic_deviation_pct,
    )

    if valid_rr.size < cfg.min_valid_rr_count:
        return HRVMetrics(
            valid=False,
            mean_hr_bpm=None,
            mean_rr_ms=None,
            sdnn_ms=None,
            rmssd_ms=None,
            pnn50_pct=None,
            nn50_count=0,
            valid_rr_count=int(valid_rr.size),
            rejected_rr_count=rejected,
            reason=f"Insufficient valid RR intervals ({valid_rr.size} < {cfg.min_valid_rr_count})",
        )

    mean_rr_ms = float(np.mean(valid_rr))
    mean_hr_bpm = 60000.0 / mean_rr_ms if mean_rr_ms > 0.0 else None
    sdnn_ms = float(np.std(valid_rr, ddof=1))

    diff_rr = np.diff(valid_rr)
    rmssd_ms = float(np.sqrt(np.mean(diff_rr ** 2)))
    nn50_count = int(np.sum(np.abs(diff_rr) > 50.0))
    pnn50_pct = float(nn50_count / diff_rr.size * 100.0)

    return HRVMetrics(
        valid=True,
        mean_hr_bpm=mean_hr_bpm,
        mean_rr_ms=mean_rr_ms,
        sdnn_ms=sdnn_ms,
        rmssd_ms=rmssd_ms,
        pnn50_pct=pnn50_pct,
        nn50_count=nn50_count,
        valid_rr_count=int(valid_rr.size),
        rejected_rr_count=rejected,
        reason="OK",
    )


def compute_windowed_hrv(
    peak_times_sec: np.ndarray,
    total_duration_sec: float,
    config: Optional[HRVConfig] = None,
    min_rr_ms: float = 300.0,
    max_rr_ms: float = 2000.0,
) -> List[WindowedHRVResult]:
    """Compute sliding-window HRV features across an ECG recording."""
    cfg = config or HRVConfig()
    peaks = np.asarray(peak_times_sec, dtype=np.float64)
    if total_duration_sec < cfg.window_sec or peaks.size < 2:
        return []

    results: List[WindowedHRVResult] = []
    start = 0.0
    while start + cfg.window_sec <= total_duration_sec + 1e-9:
        end = start + cfg.window_sec
        in_win = peaks[(peaks >= start) & (peaks <= end)]
        rr_win = np.diff(in_win) * 1000.0 if in_win.size >= 2 else np.array([], dtype=np.float64)
        metrics = compute_hrv_metrics(
            rr_win,
            config=cfg,
            min_rr_ms=min_rr_ms,
            max_rr_ms=max_rr_ms,
        )
        results.append(WindowedHRVResult(start_sec=start, end_sec=end, metrics=metrics))
        start += cfg.step_sec

    return results
