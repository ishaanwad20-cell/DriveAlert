"""ECG signal loaders for EDF (DROZY PSG) and CSV (AD8232/tabular) recordings."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Sequence, Union

import numpy as np
import pandas as pd
import pyedflib


@dataclass
class ECGRecording:
    """Loaded single-lead ECG waveform and metadata."""

    signal: np.ndarray
    sampling_rate_hz: float
    timestamps_sec: np.ndarray
    channel_name: str
    physical_dimension: str = "unknown"
    source_path: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def duration_sec(self) -> float:
        """Total duration of the recording in seconds."""
        if self.sampling_rate_hz <= 0.0:
            return 0.0
        return float(len(self.signal) / self.sampling_rate_hz)


def _match_ecg_channel(
    signal_labels: Sequence[str],
    channel_aliases: Iterable[str],
) -> int:
    """Find the index of the ECG channel using case-insensitive exact or substring match."""
    normalized = [label.strip().upper() for label in signal_labels]
    aliases_upper = [alias.strip().upper() for alias in channel_aliases]

    for alias in aliases_upper:
        for idx, label in enumerate(normalized):
            if label == alias:
                return idx

    for alias in aliases_upper:
        for idx, label in enumerate(normalized):
            if alias in label:
                return idx

    raise ValueError(
        f"No ECG channel matched aliases {list(channel_aliases)} "
        f"in EDF channels {list(signal_labels)}."
    )


def load_edf_ecg(
    edf_path: Union[str, Path],
    channel_aliases: Sequence[str] = ("ECG", "EKG", "ECG1", "ECG2"),
    channel_name: Optional[str] = None,
) -> ECGRecording:
    """Load an ECG channel from a European Data Format (.edf) file."""
    path = Path(edf_path)
    if not path.exists():
        raise FileNotFoundError(f"EDF file not found: {path}")

    reader = pyedflib.EdfReader(str(path))
    try:
        labels = list(reader.getSignalLabels())
        if channel_name is not None:
            idx = _match_ecg_channel(labels, [channel_name])
        else:
            idx = _match_ecg_channel(labels, channel_aliases)

        fs = float(reader.getSampleFrequency(idx))
        if fs <= 0.0:
            raise ValueError(f"Invalid sampling rate {fs} Hz for channel '{labels[idx]}'.")

        signal = np.asarray(reader.readSignal(idx), dtype=np.float64)
        header = reader.getSignalHeader(idx)
        phys_dim = str(header.get("dimension", "unknown"))
        start_dt = reader.getStartdatetime()
        timestamps_sec = np.arange(len(signal), dtype=np.float64) / fs

        return ECGRecording(
            signal=signal,
            sampling_rate_hz=fs,
            timestamps_sec=timestamps_sec,
            channel_name=labels[idx].strip(),
            physical_dimension=phys_dim,
            source_path=str(path),
            metadata={
                "available_channels": labels,
                "start_datetime": start_dt.isoformat() if start_dt else None,
            },
        )
    finally:
        reader.close()


def load_csv_ecg(
    csv_path: Union[str, Path],
    value_column: str = "ecg",
    sampling_rate_hz: Optional[float] = None,
    time_column: Optional[str] = None,
) -> ECGRecording:
    """Load a single-lead ECG signal from a CSV file (e.g., future AD8232 captures)."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV ECG file not found: {path}")

    df = pd.read_csv(path)
    if value_column not in df.columns:
        raise ValueError(
            f"Column '{value_column}' not found in {path}; available: {list(df.columns)}"
        )

    signal = df[value_column].to_numpy(dtype=np.float64)
    if time_column is not None and time_column in df.columns:
        timestamps_sec = df[time_column].to_numpy(dtype=np.float64)
        if sampling_rate_hz is None and len(timestamps_sec) >= 2:
            dt = float(np.median(np.diff(timestamps_sec)))
            if dt <= 0.0:
                raise ValueError("Timestamps in CSV must be strictly increasing.")
            sampling_rate_hz = 1.0 / dt
    else:
        if sampling_rate_hz is None or sampling_rate_hz <= 0.0:
            raise ValueError(
                "sampling_rate_hz must be provided and positive when time_column is absent."
            )
        timestamps_sec = np.arange(len(signal), dtype=np.float64) / sampling_rate_hz

    if sampling_rate_hz is None or sampling_rate_hz <= 0.0:
        raise ValueError("Resolved sampling_rate_hz must be positive.")

    return ECGRecording(
        signal=signal,
        sampling_rate_hz=float(sampling_rate_hz),
        timestamps_sec=timestamps_sec,
        channel_name=value_column,
        physical_dimension="raw",
        source_path=str(path),
    )
