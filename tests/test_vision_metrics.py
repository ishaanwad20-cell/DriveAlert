"""Unit tests for EAR, MAR, yawn detection, and landmark input validation."""

import unittest

import numpy as np

from src.vision.face_detector import extract_landmark_subset
from src.vision.metrics import YawnDetector, compute_ear, compute_mar


class TestEARCalculation(unittest.TestCase):
    """Tests for Eye Aspect Ratio (EAR) calculation."""

    def test_open_eye_ear(self) -> None:
        # Horizontal span = 10.0, vertical spans = 3.0 and 3.0 -> EAR = (3 + 3) / (2 * 10) = 0.30
        open_eye = np.array(
            [
                [0.0, 0.0],   # P1
                [3.0, 1.5],   # P2
                [7.0, 1.5],   # P3
                [10.0, 0.0],  # P4
                [7.0, -1.5],  # P5
                [3.0, -1.5],  # P6
            ]
        )
        ear = compute_ear(open_eye)
        self.assertAlmostEqual(ear, 0.30, places=6)

    def test_closed_eye_ear(self) -> None:
        # Horizontal span = 10.0, vertical spans = 0.4 and 0.4 -> EAR = 0.04
        closed_eye = np.array(
            [
                [0.0, 0.0],
                [3.0, 0.2],
                [7.0, 0.2],
                [10.0, 0.0],
                [7.0, -0.2],
                [3.0, -0.2],
            ]
        )
        ear = compute_ear(closed_eye)
        self.assertAlmostEqual(ear, 0.04, places=6)

    def test_ear_accepts_3d_landmarks(self) -> None:
        eye_3d = np.array(
            [
                [0.0, 0.0, 0.1],
                [3.0, 1.0, 0.2],
                [7.0, 1.0, 0.2],
                [10.0, 0.0, 0.1],
                [7.0, -1.0, 0.2],
                [3.0, -1.0, 0.2],
            ]
        )
        self.assertAlmostEqual(compute_ear(eye_3d), 0.20, places=6)

    def test_ear_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            compute_ear(None)  # type: ignore[arg-type]

        # Incomplete landmark count (5 instead of 6)
        with self.assertRaises(ValueError):
            compute_ear(np.zeros((5, 2)))

        # NaN coordinate
        bad_nan = np.ones((6, 2))
        bad_nan[2, 1] = np.nan
        with self.assertRaises(ValueError):
            compute_ear(bad_nan)

        # Zero horizontal eye width (P1 == P4)
        degenerate = np.array(
            [
                [5.0, 0.0],
                [4.0, 1.0],
                [6.0, 1.0],
                [5.0, 0.0],
                [6.0, -1.0],
                [4.0, -1.0],
            ]
        )
        with self.assertRaises(ValueError):
            compute_ear(degenerate)


class TestMARCalculationAndYawn(unittest.TestCase):
    """Tests for Mouth Aspect Ratio (MAR) and sustained yawn detection."""

    def test_closed_and_open_mouth_mar_8_points(self) -> None:
        # Width = 20.0; 3 vertical pairs = 1.0 each -> MAR = 3 / (2 * 20) = 0.075
        closed_mouth = np.array(
            [
                [0.0, 0.0],
                [5.0, 0.5],
                [10.0, 0.5],
                [15.0, 0.5],
                [20.0, 0.0],
                [15.0, -0.5],
                [10.0, -0.5],
                [5.0, -0.5],
            ]
        )
        self.assertAlmostEqual(compute_mar(closed_mouth), 0.075, places=6)

        # Width = 20.0; 3 vertical pairs = 10.0 each -> MAR = 30 / 40 = 0.75
        yawn_mouth = np.array(
            [
                [0.0, 0.0],
                [5.0, 5.0],
                [10.0, 5.0],
                [15.0, 5.0],
                [20.0, 0.0],
                [15.0, -5.0],
                [10.0, -5.0],
                [5.0, -5.0],
            ]
        )
        self.assertAlmostEqual(compute_mar(yawn_mouth), 0.75, places=6)

    def test_mar_invalid_inputs(self) -> None:
        with self.assertRaises(ValueError):
            compute_mar(np.zeros((4, 2)))
        with self.assertRaises(ValueError):
            compute_mar(np.zeros((8, 1)))  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            compute_mar(np.full((8, 2), np.inf))

    def test_yawn_detector_ignores_brief_speech_and_counts_sustained_yawn(self) -> None:
        detector = YawnDetector(mar_threshold=0.60, min_duration_sec=1.2)

        # Brief opening (0.5s) -> should NOT trigger possible yawn
        s1 = detector.update(0.70, timestamp=0.0)
        s2 = detector.update(0.72, timestamp=0.5)
        s3 = detector.update(0.20, timestamp=0.6)
        self.assertFalse(s1.possible_yawn)
        self.assertFalse(s2.possible_yawn)
        self.assertFalse(s3.possible_yawn)
        self.assertEqual(detector.yawn_count, 0)

        # Sustained opening (>= 1.2s) -> flags possible yawn and counts once
        detector.update(0.75, timestamp=2.0)
        s_mid = detector.update(0.78, timestamp=2.8)
        self.assertFalse(s_mid.possible_yawn)
        s_yawn = detector.update(0.80, timestamp=3.3)
        s_cont = detector.update(0.76, timestamp=3.8)
        self.assertTrue(s_yawn.possible_yawn)
        self.assertTrue(s_cont.possible_yawn)
        self.assertEqual(detector.yawn_count, 1)

        # Missing face resets open timer cleanly
        s_missing = detector.update(None, timestamp=4.0)
        self.assertFalse(s_missing.possible_yawn)
        self.assertIsNone(s_missing.mar)
        self.assertEqual(s_missing.yawn_count, 1)


class TestLandmarkSubsetExtraction(unittest.TestCase):
    """Tests for safe landmark subset extraction on incomplete/missing inputs."""

    def test_extract_landmark_subset_handles_invalid_cases(self) -> None:
        self.assertIsNone(extract_landmark_subset(None, [0, 1, 2]))
        self.assertIsNone(extract_landmark_subset(np.zeros((5, 2)), [0, 5]))
        self.assertIsNone(extract_landmark_subset(np.zeros((5, 2)), [-1, 2]))

        pts_with_nan = np.ones((10, 3))
        pts_with_nan[3, 0] = np.nan
        self.assertIsNone(extract_landmark_subset(pts_with_nan, [1, 3, 5]))

        valid = extract_landmark_subset(np.arange(30, dtype=float).reshape(10, 3), [0, 2, 4])
        self.assertIsNotNone(valid)
        self.assertEqual(valid.shape, (3, 2))  # type: ignore[union-attr]


if __name__ == "__main__":
    unittest.main()
