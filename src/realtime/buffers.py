"""Thread-safe monotonic rolling buffers for camera behavioral observations and ECG samples."""

from bisect import bisect_left, bisect_right
import threading
from typing import Dict, List, Optional, Tuple

import numpy as np

from src.realtime.types import VisionObservation


class VisionRollingBuffer:
    """Thread-safe, bounded, monotonic-ordered rolling buffer of VisionObservation objects."""

    def __init__(
        self,
        retention_sec: float = 90.0,
        max_entries: int = 4500,
        duplicate_eps_sec: float = 1e-6,
    ) -> None:
        if retention_sec <= 0.0 or max_entries < 1:
            raise ValueError("retention_sec must be positive and max_entries >= 1.")
        self.retention_sec = float(retention_sec)
        self.max_entries = int(max_entries)
        self.duplicate_eps_sec = float(duplicate_eps_sec)

        self._lock = threading.RLock()
        self._times: List[float] = []
        self._items: List[VisionObservation] = []
        self.duplicate_count: int = 0
        self.out_of_order_count: int = 0
        self.dropped_stale_count: int = 0

    def append(self, obs: VisionObservation) -> bool:
        """Insert a VisionObservation keeping monotonic timestamp order without duplicates."""
        t = float(obs.monotonic_sec)
        if not np.isfinite(t):
            return False

        with self._lock:
            if not self._times:
                self._times.append(t)
                self._items.append(obs)
                return True

            latest = self._times[-1]
            if t < latest - self.retention_sec:
                self.dropped_stale_count += 1
                return False

            if t > latest + self.duplicate_eps_sec:
                self._times.append(t)
                self._items.append(obs)
            else:
                if abs(t - latest) <= self.duplicate_eps_sec:
                    self.duplicate_count += 1
                    return False
                idx = bisect_left(self._times, t)
                if idx < len(self._times) and abs(self._times[idx] - t) <= self.duplicate_eps_sec:
                    self.duplicate_count += 1
                    return False
                if idx > 0 and abs(self._times[idx - 1] - t) <= self.duplicate_eps_sec:
                    self.duplicate_count += 1
                    return False
                self._times.insert(idx, t)
                self._items.insert(idx, obs)
                self.out_of_order_count += 1

            self._prune_locked()
            return True

    def _prune_locked(self) -> None:
        if not self._times:
            return
        cutoff = self._times[-1] - self.retention_sec
        cut_idx = bisect_left(self._times, cutoff)
        if cut_idx > 0:
            del self._times[:cut_idx]
            del self._items[:cut_idx]
        if len(self._times) > self.max_entries:
            excess = len(self._times) - self.max_entries
            del self._times[:excess]
            del self._items[:excess]

    def get_window(self, start_sec: float, end_sec: float) -> List[VisionObservation]:
        """Return observations in [start_sec, end_sec] inclusive."""
        with self._lock:
            lo = bisect_left(self._times, start_sec)
            hi = bisect_right(self._times, end_sec)
            return list(self._items[lo:hi])

    def get_recent(self, max_count: int = 180) -> List[VisionObservation]:
        """Return up to the latest max_count observations."""
        with self._lock:
            if max_count <= 0:
                return []
            return list(self._items[-max_count:])

    def snapshot_stats(self) -> Dict[str, Optional[float]]:
        """Return current buffer span, count, and latest timestamp."""
        with self._lock:
            if not self._times:
                return {
                    "count": 0.0,
                    "earliest_sec": None,
                    "latest_sec": None,
                    "span_sec": 0.0,
                }
            return {
                "count": float(len(self._times)),
                "earliest_sec": float(self._times[0]),
                "latest_sec": float(self._times[-1]),
                "span_sec": float(self._times[-1] - self._times[0]),
            }


class ECGRollingBuffer:
    """Thread-safe, bounded, monotonic-ordered rolling buffer of raw ECG samples."""

    def __init__(
        self,
        retention_sec: float = 90.0,
        max_samples: int = 90000,
        duplicate_eps_sec: float = 1e-7,
    ) -> None:
        if retention_sec <= 0.0 or max_samples < 64:
            raise ValueError("retention_sec must be positive and max_samples >= 64.")
        self.retention_sec = float(retention_sec)
        self.max_samples = int(max_samples)
        self.duplicate_eps_sec = float(duplicate_eps_sec)

        self._lock = threading.RLock()
        self._times: List[float] = []
        self._values: List[float] = []
        self._saturated: List[bool] = []
        self._flatline_blocks: List[Tuple[float, float, bool]] = []
        self.duplicate_count: int = 0
        self.out_of_order_count: int = 0
        self.dropped_stale_count: int = 0

    def append_block(
        self,
        timestamps_sec: np.ndarray,
        values: np.ndarray,
        *,
        saturated_mask: Optional[np.ndarray] = None,
        flatline_flag: bool = False,
    ) -> int:
        """Append a batch of timestamped ECG samples safely, returning number accepted."""
        ts_arr = np.asarray(timestamps_sec, dtype=np.float64)
        val_arr = np.asarray(values, dtype=np.float64)
        if ts_arr.ndim != 1 or val_arr.ndim != 1 or ts_arr.size != val_arr.size:
            raise ValueError("timestamps_sec and values must be 1D arrays of equal length.")
        if ts_arr.size == 0:
            return 0

        if saturated_mask is not None:
            sat_arr = np.asarray(saturated_mask, dtype=bool)
        else:
            sat_arr = np.zeros(ts_arr.size, dtype=bool)

        finite_mask = np.isfinite(ts_arr) & np.isfinite(val_arr)
        if not np.any(finite_mask):
            return 0
        ts_arr = ts_arr[finite_mask]
        val_arr = val_arr[finite_mask]
        sat_arr = sat_arr[finite_mask]

        # Ensure batch itself is sorted monotonically
        if ts_arr.size > 1 and np.any(np.diff(ts_arr) < 0.0):
            order = np.argsort(ts_arr, kind="mergesort")
            ts_arr = ts_arr[order]
            val_arr = val_arr[order]
            sat_arr = sat_arr[order]
            self.out_of_order_count += 1

        accepted = 0
        with self._lock:
            # Fast path when incoming sorted block strictly follows current latest timestamp
            is_strictly_newer = (
                not self._times or float(ts_arr[0]) > self._times[-1] + self.duplicate_eps_sec
            )
            if is_strictly_newer and (
                ts_arr.size == 1 or bool(np.all(np.diff(ts_arr) > self.duplicate_eps_sec))
            ):
                self._times.extend(ts_arr.tolist())
                self._values.extend(val_arr.tolist())
                self._saturated.extend(sat_arr.tolist())
                accepted = int(ts_arr.size)
            else:
                for t_val, sig_val, sat_val in zip(
                    ts_arr.tolist(), val_arr.tolist(), sat_arr.tolist()
                ):
                    if self._times and t_val < self._times[-1] - self.retention_sec:
                        self.dropped_stale_count += 1
                        continue
                    if not self._times or t_val > self._times[-1] + self.duplicate_eps_sec:
                        self._times.append(t_val)
                        self._values.append(sig_val)
                        self._saturated.append(bool(sat_val))
                        accepted += 1
                    else:
                        idx = bisect_left(self._times, t_val)
                        dup_after = (
                            idx < len(self._times)
                            and abs(self._times[idx] - t_val) <= self.duplicate_eps_sec
                        )
                        dup_before = (
                            idx > 0
                            and abs(self._times[idx - 1] - t_val) <= self.duplicate_eps_sec
                        )
                        if dup_after or dup_before:
                            self.duplicate_count += 1
                            continue
                        self._times.insert(idx, t_val)
                        self._values.insert(idx, sig_val)
                        self._saturated.insert(idx, bool(sat_val))
                        self.out_of_order_count += 1
                        accepted += 1

            if accepted > 0:
                self._flatline_blocks.append(
                    (float(ts_arr[0]), float(ts_arr[-1]), bool(flatline_flag))
                )
            self._prune_locked()
        return accepted

    def _prune_locked(self) -> None:
        if not self._times:
            return
        cutoff = self._times[-1] - self.retention_sec
        cut_idx = bisect_left(self._times, cutoff)
        if cut_idx > 0:
            del self._times[:cut_idx]
            del self._values[:cut_idx]
            del self._saturated[:cut_idx]
        if len(self._times) > self.max_samples:
            excess = len(self._times) - self.max_samples
            del self._times[:excess]
            del self._values[:excess]
            del self._saturated[:excess]
        self._flatline_blocks = [
            blk for blk in self._flatline_blocks if blk[1] >= cutoff
        ]

    def get_window(
        self, start_sec: float, end_sec: float
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return (timestamps_sec, values, saturated_mask) for [start_sec, end_sec]."""
        with self._lock:
            lo = bisect_left(self._times, start_sec)
            hi = bisect_right(self._times, end_sec)
            return (
                np.asarray(self._times[lo:hi], dtype=np.float64),
                np.asarray(self._values[lo:hi], dtype=np.float64),
                np.asarray(self._saturated[lo:hi], dtype=bool),
            )

    def get_recent(self, duration_sec: float = 6.0) -> Tuple[np.ndarray, np.ndarray]:
        """Return (timestamps_sec, values) for the trailing duration_sec seconds."""
        with self._lock:
            if not self._times:
                return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
            end = self._times[-1]
            start = end - max(0.0, duration_sec)
            lo = bisect_left(self._times, start)
            return (
                np.asarray(self._times[lo:], dtype=np.float64),
                np.asarray(self._values[lo:], dtype=np.float64),
            )

    def has_flatline_in_window(self, start_sec: float, end_sec: float) -> bool:
        """Check if any contributing block overlapping [start_sec, end_sec] reported flatline."""
        with self._lock:
            return any(
                flag and blk_end >= start_sec and blk_start <= end_sec
                for blk_start, blk_end, flag in self._flatline_blocks
            )

    def snapshot_stats(self) -> Dict[str, Optional[float]]:
        """Return sample count, earliest/latest timestamps, span, and estimated Fs."""
        with self._lock:
            n = len(self._times)
            if n == 0:
                return {
                    "count": 0.0,
                    "earliest_sec": None,
                    "latest_sec": None,
                    "span_sec": 0.0,
                    "measured_fs_hz": 0.0,
                }
            span = float(self._times[-1] - self._times[0])
            fs = ((n - 1) / span) if (n >= 2 and span > 0.0) else 0.0
            return {
                "count": float(n),
                "earliest_sec": float(self._times[0]),
                "latest_sec": float(self._times[-1]),
                "span_sec": span,
                "measured_fs_hz": float(fs),
            }
