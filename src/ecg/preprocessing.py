"""ECG signal conditioning: DC removal, bandpass filtering, and mains notch filtering."""

from typing import Optional, Sequence, Union

import numpy as np
from scipy.signal import butter, filtfilt, iirnotch, sosfiltfilt

from src.ecg.config import PreprocessingConfig


def _validate_signal(signal: Union[np.ndarray, Sequence[float]], sampling_rate_hz: float) -> np.ndarray:
    """Validate 1D finite ECG signal array and positive sampling rate."""
    if signal is None:
        raise ValueError("ECG signal cannot be None.")
    if sampling_rate_hz <= 0.0 or not np.isfinite(sampling_rate_hz):
        raise ValueError(f"sampling_rate_hz must be finite and positive, got {sampling_rate_hz}.")

    arr = np.asarray(signal, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"ECG signal must be 1D, got shape {arr.shape}.")
    if arr.size < 16:
        raise ValueError(f"ECG signal is too short for filtering (len={arr.size}).")
    if not np.all(np.isfinite(arr)):
        raise ValueError("ECG signal contains NaN or infinite values.")
    return arr


def preprocess_ecg(
    signal: Union[np.ndarray, Sequence[float]],
    sampling_rate_hz: float,
    config: Optional[PreprocessingConfig] = None,
) -> np.ndarray:
    """Apply DC removal, zero-phase Butterworth bandpass, and optional notch filtering."""
    cfg = config or PreprocessingConfig()
    data = _validate_signal(signal, sampling_rate_hz).copy()

    if cfg.remove_dc_offset:
        data = data - float(np.mean(data))

    nyquist = 0.5 * sampling_rate_hz
    if cfg.bandpass_high_hz >= nyquist:
        raise ValueError(
            f"bandpass_high_hz ({cfg.bandpass_high_hz} Hz) must be < Nyquist ({nyquist} Hz)."
        )
    if cfg.bandpass_low_hz <= 0.0 or cfg.bandpass_low_hz >= cfg.bandpass_high_hz:
        raise ValueError("Invalid bandpass cutoff frequencies.")

    sos = butter(
        N=cfg.filter_order,
        Wn=[cfg.bandpass_low_hz, cfg.bandpass_high_hz],
        btype="bandpass",
        fs=sampling_rate_hz,
        output="sos",
    )
    filtered = sosfiltfilt(sos, data)

    if cfg.notch_freq_hz is not None and 0.0 < cfg.notch_freq_hz < nyquist:
        b_notch, a_notch = iirnotch(
            w0=cfg.notch_freq_hz,
            Q=cfg.notch_quality,
            fs=sampling_rate_hz,
        )
        filtered = filtfilt(b_notch, a_notch, filtered)

    return filtered
