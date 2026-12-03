"""Blink detection and sliding-window blink-rate tracking."""

from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Deque, Optional

import numpy as np


class BlinkState(str, Enum):
    """Finite eye-state values for blink tracking."""

    OPEN = "OPEN"
    CLOSED = "CLOSED"


@dataclass
class BlinkStatus:
    """Output snapshot returned by BlinkDetector.update()."""

    state: BlinkState
    blink_count: int
    blink_rate_bpm: float
    eyes_closed: bool
    closure_duration_sec: float
    prolonged_closure: bool
    blink_detected_this_frame: bool


class BlinkDetector:
    """Detects completed blinks (closure + reopening) and computes sliding-window blink rate.

    A prolonged closure increments blink_count at most once when the eyes reopen,
    preventing a single long eye closure from being counted as multiple blinks.
    """

    def __init__(
        self,
        ear_threshold: float = 0.23,
        min_closed_frames: int = 2,
        rate_window_sec: float = 60.0,
        min_rate_elapsed_sec: float = 3.0,
        prolonged_closure_sec: float = 0.8,
    ) -> None:
        if not (0.0 < ear_threshold < 1.0):
            raise ValueError("ear_threshold must be between 0 and 1.")
        if min_closed_frames < 1:
            raise ValueError("min_closed_frames must be >= 1.")
        if rate_window_sec <= 0.0:
            raise ValueError("rate_window_sec must be positive.")
        if min_rate_elapsed_sec <= 0.0:
            raise ValueError("min_rate_elapsed_sec must be positive.")

        self.ear_threshold = ear_threshold
        self.min_closed_frames = min_closed_frames
        self.rate_window_sec = rate_window_sec
        self.min_rate_elapsed_sec = min_rate_elapsed_sec
        self.prolonged_closure_sec = prolonged_closure_sec

        self.state: BlinkState = BlinkState.OPEN
        self.blink_count: int = 0
        self._below_threshold_frames: int = 0
        self._closure_start_time: Optional[float] = None
        self._start_time: Optional[float] = None
        self._blink_timestamps: Deque[float] = deque()

    def _prune_old_blinks(self, now: float) -> None:
        cutoff = now - self.rate_window_sec
        while self._blink_timestamps and self._blink_timestamps[0] < cutoff:
            self._blink_timestamps.popleft()

    def _compute_blink_rate_bpm(self, now: float) -> float:
        self._prune_old_blinks(now)
        if self._start_time is None or not self._blink_timestamps:
            return 0.0
        elapsed = max(now - self._start_time, self.min_rate_elapsed_sec)
        effective_window = min(elapsed, self.rate_window_sec)
        return len(self._blink_timestamps) * (60.0 / effective_window)

    def update(self, ear: Optional[float], timestamp: float) -> BlinkStatus:
        """Process one frame's average EAR at timestamp (seconds) and update blink state."""
        if self._start_time is None:
            self._start_time = timestamp

        blink_this_frame = False

        if ear is None or not np.isfinite(ear):
            # Missing face: clear tentative pre-closure frame count without fabricating a blink.
            self._below_threshold_frames = 0
            if self.state == BlinkState.CLOSED:
                self.state = BlinkState.OPEN
                self._closure_start_time = None
            return BlinkStatus(
                state=self.state,
                blink_count=self.blink_count,
                blink_rate_bpm=self._compute_blink_rate_bpm(timestamp),
                eyes_closed=False,
                closure_duration_sec=0.0,
                prolonged_closure=False,
                blink_detected_this_frame=False,
            )

        if ear < self.ear_threshold:
            self._below_threshold_frames += 1
            if self._closure_start_time is None:
                self._closure_start_time = timestamp
            if self.state == BlinkState.OPEN and self._below_threshold_frames >= self.min_closed_frames:
                self.state = BlinkState.CLOSED
        else:
            if self.state == BlinkState.CLOSED:
                self.blink_count += 1
                self._blink_timestamps.append(timestamp)
                blink_this_frame = True
                self.state = BlinkState.OPEN
            self._below_threshold_frames = 0
            self._closure_start_time = None

        eyes_closed = self.state == BlinkState.CLOSED
        closure_duration = (
            max(0.0, timestamp - self._closure_start_time)
            if eyes_closed and self._closure_start_time is not None
            else 0.0
        )
        prolonged = eyes_closed and closure_duration >= self.prolonged_closure_sec

        return BlinkStatus(
            state=self.state,
            blink_count=self.blink_count,
            blink_rate_bpm=self._compute_blink_rate_bpm(timestamp),
            eyes_closed=eyes_closed,
            closure_duration_sec=closure_duration,
            prolonged_closure=prolonged,
            blink_detected_this_frame=blink_this_frame,
        )
