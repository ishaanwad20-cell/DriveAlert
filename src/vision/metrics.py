"""Eye Aspect Ratio (EAR), Mouth Aspect Ratio (MAR), and yawn detection metrics."""

from dataclasses import dataclass
from typing import Optional, Sequence, Union

import numpy as np


def _validate_landmark_points(
    points: Union[np.ndarray, Sequence[Sequence[float]]],
    expected_counts: tuple[int, ...],
    name: str,
) -> np.ndarray:
    """Convert and validate 2D/3D landmark coordinate arrays."""
    if points is None:
        raise ValueError(f"{name} landmarks cannot be None.")

    arr = np.asarray(points, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 2:
        raise ValueError(
            f"{name} landmarks must be a 2D array with at least 2 columns, got shape {arr.shape}."
        )
    if arr.shape[0] not in expected_counts:
        raise ValueError(
            f"{name} landmarks must have {expected_counts} points, got {arr.shape[0]}."
        )
    coords = arr[:, :2]
    if not np.all(np.isfinite(coords)):
        raise ValueError(f"{name} landmarks contain NaN or infinite coordinates.")
    return coords


def compute_ear(eye_landmarks: Union[np.ndarray, Sequence[Sequence[float]]]) -> float:
    """Compute the Eye Aspect Ratio (EAR) for 6 ordered eye landmarks [P1..P6].

    Formula:
        EAR = (||P2 - P6|| + ||P3 - P5||) / (2 * ||P1 - P4||)
    """
    pts = _validate_landmark_points(eye_landmarks, (6,), "Eye")
    p1, p2, p3, p4, p5, p6 = pts

    vertical_1 = float(np.linalg.norm(p2 - p6))
    vertical_2 = float(np.linalg.norm(p3 - p5))
    horizontal = float(np.linalg.norm(p1 - p4))

    if horizontal <= 1e-6:
        raise ValueError("Horizontal eye landmark distance is near zero; cannot compute EAR.")

    return (vertical_1 + vertical_2) / (2.0 * horizontal)


def compute_mar(mouth_landmarks: Union[np.ndarray, Sequence[Sequence[float]]]) -> float:
    """Compute the Mouth Aspect Ratio (MAR) for 6- or 8-point ordered mouth landmarks.

    For 8 points [P1..P8] (inner/outer corners P1, P5 and 3 vertical pairs):
        MAR = (||P2 - P8|| + ||P3 - P7|| + ||P4 - P6||) / (2 * ||P1 - P5||)

    For 6 points [P1..P6] (corners P1, P4 and 2 vertical pairs):
        MAR = (||P2 - P6|| + ||P3 - P5||) / (2 * ||P1 - P4||)
    """
    pts = _validate_landmark_points(mouth_landmarks, (6, 8), "Mouth")

    if pts.shape[0] == 8:
        p1, p2, p3, p4, p5, p6, p7, p8 = pts
        vertical_sum = (
            float(np.linalg.norm(p2 - p8))
            + float(np.linalg.norm(p3 - p7))
            + float(np.linalg.norm(p4 - p6))
        )
        horizontal = float(np.linalg.norm(p1 - p5))
    else:
        p1, p2, p3, p4, p5, p6 = pts
        vertical_sum = float(np.linalg.norm(p2 - p6)) + float(np.linalg.norm(p3 - p5))
        horizontal = float(np.linalg.norm(p1 - p4))

    if horizontal <= 1e-6:
        raise ValueError("Horizontal mouth landmark distance is near zero; cannot compute MAR.")

    return vertical_sum / (2.0 * horizontal)


@dataclass
class YawnStatus:
    """Current state reported by YawnDetector."""

    mar: Optional[float]
    mouth_open: bool
    possible_yawn: bool
    yawn_count: int
    open_duration_sec: float


class YawnDetector:
    """Sustained-opening detector to distinguish possible yawns from brief speech."""

    def __init__(
        self,
        mar_threshold: float = 0.60,
        min_duration_sec: float = 1.2,
    ) -> None:
        if mar_threshold <= 0.0:
            raise ValueError("mar_threshold must be positive.")
        if min_duration_sec < 0.0:
            raise ValueError("min_duration_sec must be >= 0.")

        self.mar_threshold = mar_threshold
        self.min_duration_sec = min_duration_sec
        self._open_start_time: Optional[float] = None
        self._counted_current_yawn: bool = False
        self.yawn_count: int = 0

    def update(self, mar: Optional[float], timestamp: float) -> YawnStatus:
        """Update yawn state with the current MAR value and monotonic timestamp (seconds)."""
        if mar is None or not np.isfinite(mar):
            self._open_start_time = None
            self._counted_current_yawn = False
            return YawnStatus(
                mar=None,
                mouth_open=False,
                possible_yawn=False,
                yawn_count=self.yawn_count,
                open_duration_sec=0.0,
            )

        if mar >= self.mar_threshold:
            if self._open_start_time is None:
                self._open_start_time = timestamp
                self._counted_current_yawn = False

            duration = max(0.0, timestamp - self._open_start_time)
            possible_yawn = duration >= self.min_duration_sec
            if possible_yawn and not self._counted_current_yawn:
                self.yawn_count += 1
                self._counted_current_yawn = True

            return YawnStatus(
                mar=float(mar),
                mouth_open=True,
                possible_yawn=possible_yawn,
                yawn_count=self.yawn_count,
                open_duration_sec=duration,
            )

        self._open_start_time = None
        self._counted_current_yawn = False
        return YawnStatus(
            mar=float(mar),
            mouth_open=False,
            possible_yawn=False,
            yawn_count=self.yawn_count,
            open_duration_sec=0.0,
        )
