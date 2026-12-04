"""Module 6 FrameSource adapter backed by the local browser camera queue."""

from __future__ import annotations

import logging
import time
from typing import Optional, Tuple

import numpy as np

from src.local_bridge.frame_queue import BoundedCameraFrameQueue
from src.vision.webcam import WebcamError


logger = logging.getLogger(__name__)


class BridgeFrameSource:
    """Implements Module 6 ``FrameSource`` without opening any OS webcam device.

    Consumes validated, sequence-ordered BGR frames pushed by
    ``LocalCameraBridgeServer`` into ``BoundedCameraFrameQueue``. Preserves
    monotonic timestamps and lets ``CameraWorker`` cleanly handle timeouts and
    reconnects without creating duplicate camera hardware streams.
    """

    def __init__(
        self,
        frame_queue: BoundedCameraFrameQueue,
        *,
        read_timeout_sec: float = 3.0,
        fallback_fps: float = 10.0,
    ) -> None:
        self._queue = frame_queue
        self._read_timeout_sec = max(0.2, float(read_timeout_sec))
        self._fallback_fps = max(1.0, float(fallback_fps))
        self._opened: bool = False
        self._permanently_closed: bool = False
        self.last_frame_monotonic_sec: Optional[float] = None
        self._prev_read_mono: Optional[float] = None

    def open(self) -> None:
        """Activate consumption from the shared bounded queue."""
        if self._permanently_closed:
            raise WebcamError("BridgeFrameSource has been permanently closed.")
        self._opened = True

    def read(self) -> Tuple[np.ndarray, float]:
        """Wait up to ``read_timeout_sec`` for the next validated BGR frame."""
        if not self._opened or self._permanently_closed:
            raise WebcamError("BridgeFrameSource is not open.")

        item = self._queue.pop(timeout_sec=self._read_timeout_sec)
        if item is None:
            if self._permanently_closed:
                raise EOFError("Local camera bridge shut down.")
            raise WebcamError(
                "Timed out waiting for browser camera frame on local bridge."
            )

        now_mono = item.host_monotonic_sec
        self.last_frame_monotonic_sec = now_mono

        metrics = self._queue.snapshot_metrics()
        measured_fps = float(metrics.get("arrival_fps", 0.0))
        if measured_fps <= 0.0 and self._prev_read_mono is not None:
            dt = now_mono - self._prev_read_mono
            if dt > 0:
                measured_fps = 1.0 / dt
        self._prev_read_mono = now_mono

        fps_out = measured_fps if measured_fps > 0.0 else self._fallback_fps
        return item.frame_bgr, float(fps_out)

    def release(self) -> None:
        """Pause consumption cleanly (queue remains intact for browser reconnect)."""
        self._opened = False

    def close(self) -> None:
        """Permanently shut down source and wake any blocked ``read()`` callers."""
        self._permanently_closed = True
        self._opened = False
        self._queue.close()

    def reset_for_restart(self) -> None:
        """Reset permanent close flag when runner explicitly restarts."""
        self._permanently_closed = False
        self._prev_read_mono = None
        self.last_frame_monotonic_sec = None
        self._queue.reopen()
