"""Head-pose estimation (pitch, yaw, roll) via OpenCV solvePnP."""

from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np

from src.vision.config import HeadPoseConfig
from src.vision.face_detector import extract_landmark_subset

# MediaPipe 478-landmark indices matching the 6 canonical 3D facial anchor points:
# Nose tip (1), Chin (152), Subject's left eye outer corner (263),
# Subject's right eye outer corner (33), Subject's left mouth corner (291),
# Subject's right mouth corner (61).
HEAD_POSE_LANDMARK_INDICES = [1, 152, 263, 33, 291, 61]

# Canonical 3D facial model in millimeters in OpenCV camera-aligned coordinates
# (+X: image right, +Y: image down, +Z: deeper away from camera).
MODEL_POINTS_3D = np.array(
    [
        [0.0, 0.0, 0.0],          # Nose tip
        [0.0, 63.6, 12.5],        # Chin
        [43.3, -32.7, 26.0],      # Left eye outer corner (image right)
        [-43.3, -32.7, 26.0],     # Right eye outer corner (image left)
        [28.9, 28.9, 24.1],       # Left mouth corner (image right)
        [-28.9, 28.9, 24.1],      # Right mouth corner (image left)
    ],
    dtype=np.float64,
)


@dataclass
class HeadPoseResult:
    """Estimated head orientation and diagnostic validity."""

    valid: bool
    pitch: Optional[float] = None
    yaw: Optional[float] = None
    roll: Optional[float] = None
    rvec: Optional[np.ndarray] = None
    tvec: Optional[np.ndarray] = None
    reason: str = "OK"


class HeadPoseEstimator:
    """Estimates driver head orientation using 6-point facial landmarks and cv2.solvePnP."""

    def __init__(self, config: Optional[HeadPoseConfig] = None) -> None:
        self.config = config or HeadPoseConfig()
        self._smoothed_angles: Optional[Tuple[float, float, float]] = None

    @staticmethod
    def _build_camera_matrix(frame_width: int, frame_height: int) -> np.ndarray:
        focal_length = float(frame_width)
        center_x = frame_width / 2.0
        center_y = frame_height / 2.0
        return np.array(
            [
                [focal_length, 0.0, center_x],
                [0.0, focal_length, center_y],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    @staticmethod
    def _wrap_angle_deg(angle: float) -> float:
        """Normalize angle to [-180, 180] degrees."""
        wrapped = (angle + 180.0) % 360.0 - 180.0
        return wrapped

    def estimate(
        self,
        landmarks_px: Optional[np.ndarray],
        frame_width: int,
        frame_height: int,
    ) -> HeadPoseResult:
        """Estimate (pitch, yaw, roll) in degrees from detected 2D pixel landmarks."""
        if frame_width <= 0 or frame_height <= 0:
            return HeadPoseResult(valid=False, reason="Invalid frame dimensions")

        image_points = extract_landmark_subset(landmarks_px, HEAD_POSE_LANDMARK_INDICES)
        if image_points is None:
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="Missing or incomplete landmarks")

        spread_x = float(np.max(image_points[:, 0]) - np.min(image_points[:, 0]))
        spread_y = float(np.max(image_points[:, 1]) - np.min(image_points[:, 1]))
        if (
            spread_x < self.config.min_landmark_spread_px
            or spread_y < self.config.min_landmark_spread_px
        ):
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="Landmarks too small or degenerate")

        camera_matrix = self._build_camera_matrix(frame_width, frame_height)
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        success, rvec, tvec = cv2.solvePnP(
            MODEL_POINTS_3D,
            image_points.astype(np.float64),
            camera_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )

        if not success or rvec is None or tvec is None:
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="solvePnP failed")

        if not (np.all(np.isfinite(rvec)) and np.all(np.isfinite(tvec))):
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="Non-finite solvePnP output")

        if float(tvec[2, 0]) <= 0.0:
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="Estimated pose behind camera")

        rotation_matrix, _ = cv2.Rodrigues(rvec)
        angles, _, _, _, _, _ = cv2.RQDecomp3x3(rotation_matrix)
        raw_pitch = self._wrap_angle_deg(float(angles[0]))
        raw_yaw = self._wrap_angle_deg(float(angles[1]))
        raw_roll = self._wrap_angle_deg(float(angles[2]))

        if not all(np.isfinite([raw_pitch, raw_yaw, raw_roll])):
            self._smoothed_angles = None
            return HeadPoseResult(valid=False, reason="Non-finite Euler angles")

        alpha = self.config.smoothing_alpha
        if self._smoothed_angles is None or alpha >= 1.0:
            pitch, yaw, roll = raw_pitch, raw_yaw, raw_roll
        else:
            prev_p, prev_y, prev_r = self._smoothed_angles
            pitch = alpha * raw_pitch + (1.0 - alpha) * prev_p
            yaw = alpha * raw_yaw + (1.0 - alpha) * prev_y
            roll = alpha * raw_roll + (1.0 - alpha) * prev_r

        self._smoothed_angles = (pitch, yaw, roll)

        return HeadPoseResult(
            valid=True,
            pitch=pitch,
            yaw=yaw,
            roll=roll,
            rvec=rvec,
            tvec=tvec,
            reason="OK",
        )
