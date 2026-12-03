"""QRS enhancement and R-peak detection for single-lead ECG signals."""

from dataclasses import dataclass
from typing import List, Optional

import numpy as np
from scipy.signal import butter, find_peaks, sosfiltfilt

from src.ecg.config import RPeakConfig


@dataclass
class RPeakResult:
    """Detected R-peaks and derived inter-beat (RR) intervals."""

    peak_indices: np.ndarray
    peak_times_sec: np.ndarray
    rr_intervals_ms: np.ndarray
    rr_times_sec: np.ndarray
    integrated_signal: np.ndarray
    sampling_rate_hz: float


def _refine_peaks_to_signal(
    signal: np.ndarray,
    candidate_indices: np.ndarray,
    radius_samples: int,
    min_distance_samples: int,
) -> np.ndarray:
    """Snap integrated-energy peak positions to true local R-peak extrema in filtered ECG."""
    if candidate_indices.size == 0:
        return np.array([], dtype=np.int64)

    n = signal.size
    polarity_scores = []
    for idx in candidate_indices:
        lo = max(0, idx - radius_samples)
        hi = min(n, idx + radius_samples + 1)
        seg = signal[lo:hi]
        polarity_scores.append(float(np.max(seg) + np.min(seg)))
    use_positive = float(np.median(polarity_scores)) >= 0.0

    refined: List[int] = []
    for idx in candidate_indices:
        lo = max(0, idx - radius_samples)
        hi = min(n, idx + radius_samples + 1)
        seg = signal[lo:hi]
        local_offset = int(np.argmax(seg) if use_positive else np.argmin(seg))
        refined_idx = lo + local_offset
        if not refined or (refined_idx - refined[-1]) >= min_distance_samples:
            refined.append(refined_idx)
        else:
            prev_idx = refined[-1]
            prev_amp = signal[prev_idx] if use_positive else -signal[prev_idx]
            curr_amp = signal[refined_idx] if use_positive else -signal[refined_idx]
            if curr_amp > prev_amp:
                refined[-1] = refined_idx

    return np.asarray(refined, dtype=np.int64)


def _find_peaks_adaptive_chunks(
    integrated: np.ndarray,
    sampling_rate_hz: float,
    min_distance_samples: int,
    prominence_factor: float,
    adaptive_window_sec: float,
) -> np.ndarray:
    """Run local window-adaptive peak finding so transient spikes do not blind long ECGs."""
    chunk_samples = max(int(round(adaptive_window_sec * sampling_rate_hz)), min_distance_samples * 2)
    n = integrated.size
    if n <= chunk_samples:
        chunk_samples = n
        step_samples = n
    else:
        step_samples = max(1, chunk_samples // 2)

    # Collect per-chunk dynamic range to reject near-flat dropout segments.
    chunk_ranges: List[float] = []
    for start in range(0, n, step_samples):
        end = min(n, start + chunk_samples)
        seg = integrated[start:end]
        if seg.size >= max(8, min_distance_samples):
            chunk_ranges.append(float(np.percentile(seg, 96) - np.percentile(seg, 30)))
        if end == n:
            break

    if not chunk_ranges:
        return np.array([], dtype=np.int64)

    median_range = float(np.median(chunk_ranges))
    min_valid_range = max(1e-12, 0.15 * median_range)

    raw_candidates: List[int] = []
    for start in range(0, n, step_samples):
        end = min(n, start + chunk_samples)
        seg = integrated[start:end]
        if seg.size < max(8, min_distance_samples):
            continue
        baseline = float(np.percentile(seg, 30))
        top = float(np.percentile(seg, 96))
        dynamic_range = max(0.0, top - baseline)
        if dynamic_range < min_valid_range:
            if end == n:
                break
            continue

        prominence = prominence_factor * dynamic_range
        height = baseline + 0.8 * prominence
        pks, _ = find_peaks(
            seg,
            height=height,
            prominence=prominence,
            distance=min_distance_samples,
        )
        raw_candidates.extend((pks + start).tolist())
        if end == n:
            break

    raw_candidates.sort()

    # Deduplicate candidates across overlapping chunks using the refractory distance.
    deduped: List[int] = []
    for idx in raw_candidates:
        if not deduped or (idx - deduped[-1]) >= min_distance_samples:
            deduped.append(idx)
        elif integrated[idx] > integrated[deduped[-1]]:
            deduped[-1] = idx

    return np.asarray(deduped, dtype=np.int64)


def detect_r_peaks(
    filtered_ecg: np.ndarray,
    sampling_rate_hz: float,
    config: Optional[RPeakConfig] = None,
) -> RPeakResult:
    """Detect R-peaks using a Pan-Tompkins-style QRS energy pipeline and local refinement."""
    cfg = config or RPeakConfig()
    if filtered_ecg is None or np.asarray(filtered_ecg).ndim != 1:
        raise ValueError("filtered_ecg must be a 1D array.")
    ecg = np.asarray(filtered_ecg, dtype=np.float64)
    if ecg.size < 16:
        raise ValueError(f"filtered_ecg too short (len={ecg.size}).")
    if not np.all(np.isfinite(ecg)):
        raise ValueError("filtered_ecg contains NaN or infinite values.")
    if sampling_rate_hz <= 0.0:
        raise ValueError("sampling_rate_hz must be positive.")

    nyquist = 0.5 * sampling_rate_hz
    qrs_high = min(cfg.qrs_high_hz, nyquist * 0.95)
    qrs_low = min(cfg.qrs_low_hz, qrs_high * 0.5)

    sos_qrs = butter(
        N=cfg.qrs_filter_order,
        Wn=[qrs_low, qrs_high],
        btype="bandpass",
        fs=sampling_rate_hz,
        output="sos",
    )
    qrs_band = sosfiltfilt(sos_qrs, ecg)

    diff_sig = np.diff(qrs_band, prepend=qrs_band[0])
    squared = diff_sig ** 2

    win_samples = max(1, int(round((cfg.integration_window_ms / 1000.0) * sampling_rate_hz)))
    kernel = np.ones(win_samples, dtype=np.float64) / float(win_samples)
    integrated = np.convolve(squared, kernel, mode="same")

    min_distance_samples = max(1, int(round((cfg.min_rr_ms / 1000.0) * sampling_rate_hz)))
    candidates = _find_peaks_adaptive_chunks(
        integrated,
        sampling_rate_hz=sampling_rate_hz,
        min_distance_samples=min_distance_samples,
        prominence_factor=cfg.prominence_factor,
        adaptive_window_sec=cfg.adaptive_window_sec,
    )

    radius_samples = max(0, int(round((cfg.search_radius_ms / 1000.0) * sampling_rate_hz)))
    peak_indices = _refine_peaks_to_signal(
        ecg, candidates, radius_samples=radius_samples, min_distance_samples=min_distance_samples
    )

    peak_times_sec = peak_indices.astype(np.float64) / sampling_rate_hz
    if peak_times_sec.size >= 2:
        rr_intervals_ms = np.diff(peak_times_sec) * 1000.0
        rr_times_sec = peak_times_sec[1:]
    else:
        rr_intervals_ms = np.array([], dtype=np.float64)
        rr_times_sec = np.array([], dtype=np.float64)

    return RPeakResult(
        peak_indices=peak_indices,
        peak_times_sec=peak_times_sec,
        rr_intervals_ms=rr_intervals_ms,
        rr_times_sec=rr_times_sec,
        integrated_signal=integrated,
        sampling_rate_hz=sampling_rate_hz,
    )
