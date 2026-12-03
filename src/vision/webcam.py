"""Webcam capture module with macOS AVFoundation support and FPS tracking."""

import platform
import time
from collections import deque
from typing import Deque, Optional, Tuple

import cv2
import numpy as np

from src.vision.config import CameraConfig


class WebcamError(RuntimeError):
    """Raised when the webcam cannot be opened, authorized, or read."""


class WebcamCapture:
    """Manages webcam initialization, frame acquisition, FPS calculation, and cleanup."""

    def __init__(self, config: Optional[CameraConfig] = None) -> None:
        self.config = config or CameraConfig()
        self._cap: Optional[cv2.VideoCapture] = None
        self._frame_times: Deque[float] = deque(maxlen=30)
        self._last_fps: float = 0.0

    def _resolve_backend(self) -> int:
        backend = self.config.backend.lower().strip()
        if backend == "avfoundation":
            return cv2.CAP_AVFOUNDATION
        if backend == "auto":
            if platform.system() == "Darwin":
                return cv2.CAP_AVFOUNDATION
            return cv2.CAP_ANY
        return cv2.CAP_ANY

    def open(self) -> None:
        """Open the configured camera device and apply resolution/FPS preferences."""
        if self._cap is not None and self._cap.isOpened():
            return

        backend_flag = self._resolve_backend()
        cap = cv2.VideoCapture(self.config.index, backend_flag)
        if not cap or not cap.isOpened():
            if cap is not None:
                cap.release()
            raise WebcamError(
                f"Unable to open camera at index {self.config.index}. "
                "Verify that a camera is connected, not in use by another app, and that "
                "macOS camera permission is granted under System Settings -> Privacy & "
                "Security -> Camera for your terminal or VS Code."
            )

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(self.config.width))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self.config.height))
        cap.set(cv2.CAP_PROP_FPS, float(self.config.fps))

        self._cap = cap
        self._frame_times.clear()
        self._last_fps = 0.0

    def is_opened(self) -> bool:
        """Return True if the underlying VideoCapture is currently open."""
        return self._cap is not None and self._cap.isOpened()

    @property
    def actual_resolution(self) -> Tuple[int, int]:
        """Return the negotiated (width, height) of the active camera stream."""
        if not self.is_opened() or self._cap is None:
            return (0, 0)
        width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        return (width, height)

    @property
    def fps(self) -> float:
        """Return the smoothed measured capture frame rate in frames per second."""
        return self._last_fps

    def read(self) -> Tuple[np.ndarray, float]:
        """Read a single frame and return (bgr_frame, measured_fps)."""
        if not self.is_opened() or self._cap is None:
            raise WebcamError("Webcam is not opened. Call open() before read().")

        ret, frame = self._cap.read()
        if not ret or frame is None or frame.size == 0:
            raise WebcamError(
                "Failed to read a valid frame from the camera. "
                "Check camera connection and macOS camera permissions."
            )

        if self.config.flip_horizontal:
            frame = cv2.flip(frame, 1)

        now = time.monotonic()
        self._frame_times.append(now)
        if len(self._frame_times) >= 2:
            elapsed = self._frame_times[-1] - self._frame_times[0]
            if elapsed > 0.0:
                self._last_fps = (len(self._frame_times) - 1) / elapsed

        return frame, self._last_fps

    def release(self) -> None:
        """Release the camera capture handle cleanly."""
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> "WebcamCapture":
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()
