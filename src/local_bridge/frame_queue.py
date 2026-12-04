"""Bounded, latency-dropping frame queue preserving sequence & monotonic timestamps."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import threading
import time
from typing import Deque, Dict, Optional

import numpy as np

from src.local_bridge.protocol import DecodedCameraPacket


@dataclass(frozen=True)
class QueuedCameraFrame:
    """Validated frame annotated with strictly increasing host monotonic timestamp."""

    seq: int
    client_ts_ms: float
    host_monotonic_sec: float
    frame_bgr: np.ndarray
    width: int
    height: int


class BoundedCameraFrameQueue:
    """Thread-safe bounded queue keeping newest frames and rejecting duplicates/out-of-order."""

    def __init__(
        self,
        *,
        maxsize: int = 5,
        stale_frame_age_sec: float = 2.0,
    ) -> None:
        self._maxsize = max(1, int(maxsize))
        self._stale_frame_age_sec = max(0.1, float(stale_frame_age_sec))
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._queue: Deque[QueuedCameraFrame] = deque()
        self._arrival_times: Deque[float] = deque(maxlen=60)

        self._last_seq: Optional[int] = None
        self._last_client_ts_ms: Optional[float] = None
        self._last_emitted_mono: float = 0.0
        self._closed: bool = False

        self.accepted_frames: int = 0
        self.dropped_frames: int = 0
        self.duplicate_rejected: int = 0
        self.out_of_order_rejected: int = 0
        self.stale_dropped: int = 0
        self.invalid_frames: int = 0

    def reset_stream_sequence(self) -> None:
        """Reset sequence tracking when a freshly paired camera stream connects."""
        with self._lock:
            self._queue.clear()
            self._arrival_times.clear()
            self._last_seq = None
            self._last_client_ts_ms = None
            self._cond.notify_all()

    def close(self) -> None:
        """Mark queue closed and wake any waiting consumer threads."""
        with self._lock:
            self._closed = True
            self._queue.clear()
            self._cond.notify_all()

    def reopen(self) -> None:
        """Allow reuse across bridge restarts cleanly."""
        with self._lock:
            self._closed = False
            self._cond.notify_all()

    def record_invalid_frame(self) -> None:
        with self._lock:
            self.invalid_frames += 1

    def push(self, packet: DecodedCameraPacket) -> bool:
        """Validate ordering, drop oldest if full, and enqueue decoded frame.

        Returns ``True`` if accepted, ``False`` if rejected as duplicate/out-of-order.
        """
        now_mono = time.monotonic()
        with self._lock:
            if self._closed:
                return False

            if self._last_seq is not None:
                if packet.seq == self._last_seq:
                    self.duplicate_rejected += 1
                    return False
                if packet.seq < self._last_seq:
                    self.out_of_order_rejected += 1
                    return False

            if (
                self._last_client_ts_ms is not None
                and packet.client_ts_ms < self._last_client_ts_ms
            ):
                self.out_of_order_rejected += 1
                return False

            self._last_seq = packet.seq
            self._last_client_ts_ms = packet.client_ts_ms

            # Guarantee >= 2ms spacing so MediaPipe integer ms timestamps never collide
            safe_mono = max(now_mono, self._last_emitted_mono + 0.002)
            self._last_emitted_mono = safe_mono

            if len(self._queue) >= self._maxsize:
                self._queue.popleft()
                self.dropped_frames += 1

            self._queue.append(
                QueuedCameraFrame(
                    seq=packet.seq,
                    client_ts_ms=packet.client_ts_ms,
                    host_monotonic_sec=safe_mono,
                    frame_bgr=packet.frame_bgr,
                    width=packet.width,
                    height=packet.height,
                )
            )
            self.accepted_frames += 1
            self._arrival_times.append(now_mono)
            self._cond.notify_all()
            return True

    def pop(self, timeout_sec: float = 3.0) -> Optional[QueuedCameraFrame]:
        """Pop the next non-stale frame, dropping stale backlog automatically."""
        deadline = time.monotonic() + max(0.05, float(timeout_sec))
        with self._lock:
            while not self._closed:
                while self._queue:
                    item = self._queue.popleft()
                    age = time.monotonic() - item.host_monotonic_sec
                    if age > self._stale_frame_age_sec and self._queue:
                        # Newer frame already waiting -> discard stale older frame
                        self.stale_dropped += 1
                        continue
                    return item

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=min(remaining, 0.25))
            return None

    def snapshot_metrics(self) -> Dict[str, float]:
        """Return bounded-queue telemetry and measured arrival FPS."""
        with self._lock:
            arrival_fps = 0.0
            if len(self._arrival_times) >= 2:
                span = self._arrival_times[-1] - self._arrival_times[0]
                if span > 0:
                    arrival_fps = (len(self._arrival_times) - 1) / span

            return {
                "accepted_frames": float(self.accepted_frames),
                "dropped_frames": float(self.dropped_frames),
                "duplicate_rejected": float(self.duplicate_rejected),
                "out_of_order_rejected": float(self.out_of_order_rejected),
                "stale_dropped": float(self.stale_dropped),
                "invalid_frames": float(self.invalid_frames),
                "queue_depth": float(len(self._queue)),
                "arrival_fps": round(arrival_fps, 2),
            }
