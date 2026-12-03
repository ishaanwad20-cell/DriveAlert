"""Face and 3D facial landmark detection using MediaPipe FaceLandmarker Tasks API."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

from src.vision.config import DetectorConfig


@dataclass
class FaceLandmarkResult:
    """Structured output from a single frame face/landmark detection pass."""

    detected: bool
    landmarks_px: Optional[np.ndarray] = None  # Shape: (N, 3), x/y in pixels, z scaled by width
    landmarks_norm: Optional[np.ndarray] = None  # Shape: (N, 3), normalized [0, 1]
    bbox: Optional[Tuple[int, int, int, int]] = None  # (x_min, y_min, x_max, y_max)


def extract_landmark_subset(
    landmarks_px: Optional[np.ndarray],
    indices: list[int],
) -> Optional[np.ndarray]:
    """Safely extract a subset of 2D/3D landmark points by index.

    Returns None if landmarks are missing, malformed, or any index is out of bounds.
    """
    if landmarks_px is None or not isinstance(landmarks_px, np.ndarray):
        return None
    if landmarks_px.ndim != 2 or landmarks_px.shape[1] < 2:
        return None
    if not indices:
        return None
    num_points = landmarks_px.shape[0]
    if any(idx < 0 or idx >= num_points for idx in indices):
        return None
    subset = landmarks_px[indices, :2]
    if not np.all(np.isfinite(subset)):
        return None
    return subset


def compute_face_bbox(
    landmarks_px: np.ndarray,
    frame_width: int,
    frame_height: int,
    padding_px: int = 10,
) -> Tuple[int, int, int, int]:
    """Compute a clipped pixel bounding box (x_min, y_min, x_max, y_max) from landmarks."""
    xs = landmarks_px[:, 0]
    ys = landmarks_px[:, 1]
    x_min = max(0, int(np.floor(np.min(xs))) - padding_px)
    y_min = max(0, int(np.floor(np.min(ys))) - padding_px)
    x_max = min(frame_width - 1, int(np.ceil(np.max(xs))) + padding_px)
    y_max = min(frame_height - 1, int(np.ceil(np.max(ys))) + padding_px)
    return (x_min, y_min, x_max, y_max)


class FaceLandmarkDetector:
    """Wrapper around MediaPipe FaceLandmarker for real-time video landmark extraction."""

    OFFICIAL_MODEL_URL = (
        "https://storage.googleapis.com/mediapipe-models/"
        "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
    )

    def __init__(self, config: Optional[DetectorConfig] = None) -> None:
        self.config = config or DetectorConfig()
        model_path = Path(self.config.model_path)
        if not model_path.exists():
            raise FileNotFoundError(
                f"MediaPipe FaceLandmarker model not found at '{model_path}'.\n"
                "Download the official Google MediaPipe FaceLandmarker task bundle with:\n"
                f"  curl -L -o {model_path} {self.OFFICIAL_MODEL_URL}"
            )

        options = vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=self.config.num_faces,
            min_face_detection_confidence=self.config.min_face_detection_confidence,
            min_face_presence_confidence=self.config.min_face_presence_confidence,
            min_tracking_confidence=self.config.min_tracking_confidence,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)
        self._last_timestamp_ms: int = -1

    def detect(self, frame_bgr: np.ndarray, timestamp_ms: int) -> FaceLandmarkResult:
        """Detect face landmarks on a BGR frame using monotonically increasing timestamp_ms."""
        if frame_bgr is None or frame_bgr.size == 0 or frame_bgr.ndim != 3:
            return FaceLandmarkResult(detected=False)

        height, width = frame_bgr.shape[:2]
        if width <= 0 or height <= 0:
            return FaceLandmarkResult(detected=False)

        # MediaPipe VIDEO mode requires strictly monotonically increasing integer timestamps.
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        result = self._landmarker.detect_for_video(mp_image, timestamp_ms)

        if not result.face_landmarks:
            return FaceLandmarkResult(detected=False)

        raw_landmarks = result.face_landmarks[0]
        landmarks_norm = np.array(
            [[lm.x, lm.y, lm.z] for lm in raw_landmarks],
            dtype=np.float64,
        )
        landmarks_px = np.column_stack(
            [
                landmarks_norm[:, 0] * width,
                landmarks_norm[:, 1] * height,
                landmarks_norm[:, 2] * width,
            ]
        )
        bbox = compute_face_bbox(landmarks_px, width, height)
        return FaceLandmarkResult(
            detected=True,
            landmarks_px=landmarks_px,
            landmarks_norm=landmarks_norm,
            bbox=bbox,
        )

    def close(self) -> None:
        """Release underlying MediaPipe FaceLandmarker resources."""
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def __enter__(self) -> "FaceLandmarkDetector":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
