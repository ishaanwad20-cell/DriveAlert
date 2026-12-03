"""Unit tests for HeadPoseEstimator, configuration loading, and missing-face pipeline handling."""

from pathlib import Path
import unittest

import cv2
import numpy as np

from src.vision.blink_detector import BlinkDetector
from src.vision.config import HeadPoseConfig, VisionConfig, load_vision_config
from src.vision.face_detector import FaceLandmarkDetector, FaceLandmarkResult
from src.vision.head_pose import (
    HEAD_POSE_LANDMARK_INDICES,
    MODEL_POINTS_3D,
    HeadPoseEstimator,
    HeadPoseResult,
)
from src.vision.metrics import YawnDetector
from src.vision.perclos import PERCLOSCalculator
from src.vision.visualizer import FrameVisualizationData, VisionVisualizer


def _build_synthetic_landmarks(
    rvec: np.ndarray,
    tvec: np.ndarray,
    width: int = 1280,
    height: int = 720,
) -> np.ndarray:
    """Create a synthetic (478, 3) landmark array with projected 6-point pose anchors."""
    cam_matrix = HeadPoseEstimator._build_camera_matrix(width, height)
    dist = np.zeros((4, 1), dtype=np.float64)
    projected, _ = cv2.projectPoints(MODEL_POINTS_3D, rvec, tvec, cam_matrix, dist)
    pts_2d = projected.reshape(-1, 2)

    landmarks = np.zeros((478, 3), dtype=np.float64)
    for idx, (x, y) in zip(HEAD_POSE_LANDMARK_INDICES, pts_2d):
        landmarks[idx, 0] = x
        landmarks[idx, 1] = y
    return landmarks


class TestHeadPoseEstimator(unittest.TestCase):
    """Tests for solvePnP head-pose estimation and invalid landmark handling."""

    def test_neutral_frontal_pose_returns_near_zero_angles(self) -> None:
        estimator = HeadPoseEstimator(HeadPoseConfig(smoothing_alpha=1.0))
        landmarks = _build_synthetic_landmarks(
            rvec=np.zeros((3, 1), dtype=np.float64),
            tvec=np.array([[0.0], [0.0], [500.0]], dtype=np.float64),
        )
        result = estimator.estimate(landmarks, frame_width=1280, frame_height=720)
        self.assertTrue(result.valid)
        self.assertAlmostEqual(result.pitch, 0.0, delta=0.5)  # type: ignore[arg-type]
        self.assertAlmostEqual(result.yaw, 0.0, delta=0.5)  # type: ignore[arg-type]
        self.assertAlmostEqual(result.roll, 0.0, delta=0.5)  # type: ignore[arg-type]

    def test_missing_or_incomplete_landmarks_handled_gracefully(self) -> None:
        estimator = HeadPoseEstimator()
        res_none = estimator.estimate(None, 1280, 720)
        self.assertFalse(res_none.valid)

        # Too few landmarks (missing indices >= 100)
        res_small = estimator.estimate(np.zeros((50, 3)), 1280, 720)
        self.assertFalse(res_small.valid)

        # Degenerate collapsed landmarks (spread < min_landmark_spread_px)
        collapsed = np.full((478, 3), 100.0)
        res_collapsed = estimator.estimate(collapsed, 1280, 720)
        self.assertFalse(res_collapsed.valid)


class TestVisionConfig(unittest.TestCase):
    """Tests for loading configs/vision.yaml."""

    def test_load_default_vision_config(self) -> None:
        cfg = load_vision_config("configs/vision.yaml")
        self.assertGreater(cfg.ear.threshold, 0.0)
        self.assertGreater(cfg.mar.threshold, 0.0)
        self.assertEqual(len(cfg.ear.left_eye_indices), 6)
        self.assertEqual(len(cfg.ear.right_eye_indices), 6)
        self.assertIn(len(cfg.mar.mouth_indices), (6, 8))
        self.assertGreater(cfg.perclos.window_sec, 0.0)
        self.assertGreater(cfg.blink.rate_window_sec, 0.0)


class TestMissingFacePipelineAndVisualization(unittest.TestCase):
    """Tests for missing face detection and OpenCV HUD rendering without a webcam."""

    def test_detector_missing_face_on_blank_frame(self) -> None:
        model_path = Path("models/face_landmarker.task")
        if not model_path.exists():
            self.skipTest("face_landmarker.task not present")
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        with FaceLandmarkDetector() as detector:
            res = detector.detect(blank, timestamp_ms=100)
            self.assertFalse(res.detected)
            self.assertIsNone(res.landmarks_px)

    def test_visualizer_renders_missing_face_frame(self) -> None:
        cfg = VisionConfig()
        visualizer = VisionVisualizer(cfg)
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        data = FrameVisualizationData(
            fps=30.0,
            face_result=FaceLandmarkResult(detected=False),
            left_ear=None,
            right_ear=None,
            avg_ear=None,
            yawn_status=YawnDetector().update(None, 1.0),
            blink_status=BlinkDetector().update(None, 1.0),
            perclos_status=PERCLOSCalculator().update(None, 1.0),
            head_pose=HeadPoseResult(valid=False, reason="No face detected"),
        )
        rendered = visualizer.render(blank, data)
        self.assertEqual(rendered.shape, blank.shape)
        self.assertGreater(int(np.sum(rendered)), 0)


if __name__ == "__main__":
    unittest.main()
