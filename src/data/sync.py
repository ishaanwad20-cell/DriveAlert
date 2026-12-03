"""Timestamp parsing and multimodal (ECG, video, PVT) synchronization verification."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple, Union

import cv2
import numpy as np
import pyedflib

from src.data.drozy_index import DROZYTrial


@dataclass
class PVTEvent:
    """Single Psychomotor Vigilance Test stimulus-response event relative to trial start."""

    stimulus_time_sec: float
    response_time_sec: float
    rt_ms: float
    is_false_start: bool  # True if RT < 100 ms per Basner & Dinges / DROZY paper
    is_lapse: bool        # True if RT >= 500 ms


@dataclass
class TrialSyncData:
    """Verified synchronization metadata and aligned time axes for a DROZY trial."""

    trial_id: str
    subject_id: int
    trial_num: int
    trial_start_dt: datetime
    edf_start_dt: datetime
    edf_duration_sec: float
    ecg_sampling_rate_hz: float
    video_frame_times_sec: np.ndarray
    video_frame_count: int
    timestamp_frame_count: int
    nominal_video_fps: float
    effective_video_fps: float
    pvt_events: List[PVTEvent]
    cam_sync_edges: Optional[int]
    start_offset_ms: float
    frame_count_matches_timestamps: bool
    sync_ok: bool
    warnings: List[str] = field(default_factory=list)


def _parse_pvt_timestamp(token: str) -> datetime:
    """Parse 'YYYY-MM-DD_hh.mm.ss.mmm' timestamp strings from DROZY pvt-rt CSVs."""
    # Pad fractional seconds to microseconds for datetime.strptime
    date_part, time_part = token.strip().split("_")
    hh, mm, ss, ms = time_part.split(".")
    micro = int(ms) * 1000
    base = datetime.strptime(f"{date_part} {hh}:{mm}:{ss}", "%Y-%m-%d %H:%M:%S")
    return base.replace(microsecond=micro)


def parse_video_timestamps(
    timestamp_path: Union[str, Path],
) -> Tuple[datetime, np.ndarray]:
    """Parse DROZY timestamps/<trial>.txt into (first_frame_dt, elapsed_times_sec)."""
    path = Path(timestamp_path)
    if not path.exists():
        raise FileNotFoundError(f"Timestamp file not found: {path}")

    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"Timestamp file is empty: {path}")

    elapsed_ms: List[float] = []
    first_dt: Optional[datetime] = None

    for idx, line in enumerate(lines):
        parts = line.split()
        if len(parts) != 8:
            raise ValueError(f"Expected 8 columns in {path} line {idx + 1}, got {len(parts)}: {line!r}")
        year, month, day, hour, minute, second, ms = (int(x) for x in parts[:7])
        el_ms = float(parts[7])
        if idx == 0:
            first_dt = datetime(year, month, day, hour, minute, second, ms * 1000)
        elapsed_ms.append(el_ms)

    assert first_dt is not None
    arr_sec = np.asarray(elapsed_ms, dtype=np.float64) / 1000.0
    if arr_sec.size >= 2 and np.any(np.diff(arr_sec) < 0.0):
        raise ValueError(f"Non-monotonic frame timestamps detected in {path}")

    return first_dt, arr_sec


def parse_pvt_events(pvt_path: Union[str, Path]) -> Tuple[datetime, List[PVTEvent]]:
    """Parse DROZY pvt-rt/<trial>.csv into (trial_start_dt, list of PVTEvent)."""
    path = Path(pvt_path)
    if not path.exists():
        raise FileNotFoundError(f"PVT file not found: {path}")

    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"PVT file is empty: {path}")

    trial_start_dt = _parse_pvt_timestamp(lines[0])
    events: List[PVTEvent] = []

    for idx, line in enumerate(lines[1:], start=2):
        parts = line.split(";")
        if len(parts) != 2:
            raise ValueError(f"Malformed PVT row in {path} line {idx}: {line!r}")
        stim_dt = _parse_pvt_timestamp(parts[0])
        resp_dt = _parse_pvt_timestamp(parts[1])
        stim_sec = (stim_dt - trial_start_dt).total_seconds()
        resp_sec = (resp_dt - trial_start_dt).total_seconds()
        rt_ms = (resp_sec - stim_sec) * 1000.0
        if rt_ms < 0.0:
            raise ValueError(f"Negative RT ({rt_ms} ms) in {path} line {idx}")

        events.append(
            PVTEvent(
                stimulus_time_sec=stim_sec,
                response_time_sec=resp_sec,
                rt_ms=rt_ms,
                is_false_start=rt_ms < 100.0,
                is_lapse=rt_ms >= 500.0,
            )
        )

    return trial_start_dt, events


def _inspect_edf_sync(edf_path: Path) -> Tuple[datetime, float, float, Optional[int]]:
    """Read EDF start datetime, duration, ECG fs, and Cam-Sync transition count."""
    reader = pyedflib.EdfReader(str(edf_path))
    try:
        labels = [lbl.strip() for lbl in reader.getSignalLabels()]
        edf_start_dt = reader.getStartdatetime()
        duration_sec = float(reader.getFileDuration())
        ecg_idx = labels.index("ECG") if "ECG" in labels else 0
        ecg_fs = float(reader.getSampleFrequency(ecg_idx))

        cam_edges: Optional[int] = None
        if "Cam-Sync" in labels:
            cam_sig = np.asarray(reader.readSignal(labels.index("Cam-Sync")), dtype=np.float64)
            if cam_sig.size >= 2:
                mid = 0.5 * (float(np.min(cam_sig)) + float(np.max(cam_sig)))
                cam_edges = int(np.sum(np.abs(np.diff(cam_sig > mid)) > 0))
        return edf_start_dt, duration_sec, ecg_fs, cam_edges
    finally:
        reader.close()


def _inspect_video_metadata(video_path: Path) -> Tuple[int, float]:
    """Read video frame count and nominal FPS without decoding all frames."""
    cap = cv2.VideoCapture(str(video_path))
    try:
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open DROZY video: {video_path}")
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        nominal_fps = float(cap.get(cv2.CAP_PROP_FPS))
        return frame_count, nominal_fps
    finally:
        cap.release()


def align_trial_modalities(
    trial: DROZYTrial,
    max_start_offset_ms: float = 1500.0,
    max_cam_sync_diff_ratio: float = 0.05,
) -> TrialSyncData:
    """Verify EDF, video, timestamp, and PVT alignment for one DROZY trial."""
    warnings: List[str] = []

    _, frame_times_sec = parse_video_timestamps(trial.timestamp_path)
    trial_start_dt, pvt_events = parse_pvt_events(trial.pvt_path)
    edf_start_dt, edf_dur_sec, ecg_fs, cam_edges = _inspect_edf_sync(trial.edf_path)
    video_frame_count, nominal_fps = _inspect_video_metadata(trial.video_path)

    ts_count = int(frame_times_sec.size)
    frame_match = video_frame_count == ts_count
    if not frame_match:
        warnings.append(
            f"Frame count mismatch: mp4={video_frame_count} vs timestamps={ts_count}"
        )

    # EDF header stores integer-second start time; trial_start_dt carries milliseconds.
    start_offset_ms = (trial_start_dt - edf_start_dt).total_seconds() * 1000.0
    if abs(start_offset_ms) > max_start_offset_ms:
        warnings.append(
            f"Start timestamp offset {start_offset_ms:.1f} ms exceeds {max_start_offset_ms:.1f} ms"
        )

    if frame_times_sec.size >= 2:
        span_sec = float(frame_times_sec[-1] - frame_times_sec[0])
        effective_fps = (frame_times_sec.size - 1) / span_sec if span_sec > 0.0 else 0.0
    else:
        effective_fps = 0.0

    if frame_times_sec.size > 0 and float(frame_times_sec[-1]) > edf_dur_sec + 1.0:
        warnings.append(
            f"Last video timestamp ({frame_times_sec[-1]:.2f}s) exceeds EDF duration ({edf_dur_sec:.2f}s)"
        )

    if cam_edges is not None and ts_count > 0:
        diff_ratio = abs(cam_edges - ts_count) / float(ts_count)
        if diff_ratio > max_cam_sync_diff_ratio:
            warnings.append(
                f"Cam-Sync edge count ({cam_edges}) differs from frames ({ts_count}) by {diff_ratio:.2%}"
            )

    sync_ok = frame_match and (abs(start_offset_ms) <= max_start_offset_ms)
    return TrialSyncData(
        trial_id=trial.trial_id,
        subject_id=trial.subject_id,
        trial_num=trial.trial_num,
        trial_start_dt=trial_start_dt,
        edf_start_dt=edf_start_dt,
        edf_duration_sec=edf_dur_sec,
        ecg_sampling_rate_hz=ecg_fs,
        video_frame_times_sec=frame_times_sec,
        video_frame_count=video_frame_count,
        timestamp_frame_count=ts_count,
        nominal_video_fps=nominal_fps,
        effective_video_fps=effective_fps,
        pvt_events=pvt_events,
        cam_sync_edges=cam_edges,
        start_offset_ms=start_offset_ms,
        frame_count_matches_timestamps=frame_match,
        sync_ok=sync_ok,
        warnings=warnings,
    )


def validate_all_trials_sync(trials: List[DROZYTrial]) -> List[TrialSyncData]:
    """Run synchronization verification across a list of indexed DROZY trials."""
    return [align_trial_modalities(trial) for trial in trials]
