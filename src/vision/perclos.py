"""Sliding-window PERCLOS (Percentage of Eye Closure) calculation."""

from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional, Tuple

import numpy as np


@dataclass
class PERCLOSStatus:
    """Current PERCLOS window summary."""

    perclos_pct: float
    valid_frames: int
    total_frames: int
    face_present_pct: float


class PERCLOSCalculator:
    """Calculates percentage of valid observed frames where eyes are closed over a window."""

    def __init__(
        self,
        window_sec: float = 60.0,
        ear_threshold: float = 0.23,
    ) -> None:
        if window_sec <= 0.0:
            raise ValueError("window_sec must be positive.")
        if not (0.0 < ear_threshold < 1.0):
            raise ValueError("ear_threshold must be between 0 and 1.")

        self.window_sec = window_sec
        self.ear_threshold = ear_threshold
        # Entries: (timestamp, is_valid_face, is_closed)
        self._samples: Deque[Tuple[float, bool, bool]] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_sec
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def update(self, ear: Optional[float], timestamp: float) -> PERCLOSStatus:
        """Record an EAR observation (or None if face missing) and return updated PERCLOS."""
        is_valid = ear is not None and bool(np.isfinite(ear))
        is_closed = bool(is_valid and ear < self.ear_threshold)

        self._samples.append((timestamp, is_valid, is_closed))
        self._prune(timestamp)

        total_frames = len(self._samples)
        valid_frames = sum(1 for _, valid, _ in self._samples if valid)
        closed_frames = sum(1 for _, valid, closed in self._samples if valid and closed)

        perclos_pct = (closed_frames / valid_frames * 100.0) if valid_frames > 0 else 0.0
        face_present_pct = (valid_frames / total_frames * 100.0) if total_frames > 0 else 0.0

        return PERCLOSStatus(
            perclos_pct=perclos_pct,
            valid_frames=valid_frames,
            total_frames=total_frames,
            face_present_pct=face_present_pct,
        )
