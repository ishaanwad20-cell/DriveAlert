"""Unit tests for BlinkDetector and PERCLOSCalculator."""

import unittest

from src.vision.blink_detector import BlinkDetector, BlinkState
from src.vision.perclos import PERCLOSCalculator


class TestBlinkDetector(unittest.TestCase):
    """Tests for blink state transitions, counting, prolonged closure, and blink rate."""

    def test_blink_state_transitions_and_counting(self) -> None:
        detector = BlinkDetector(
            ear_threshold=0.23,
            min_closed_frames=2,
            rate_window_sec=60.0,
            min_rate_elapsed_sec=3.0,
            prolonged_closure_sec=0.8,
        )

        # Open initially
        s = detector.update(0.30, timestamp=0.0)
        self.assertEqual(s.state, BlinkState.OPEN)
        self.assertEqual(s.blink_count, 0)

        # Single low frame should not transition to CLOSED when min_closed_frames=2
        s = detector.update(0.18, timestamp=0.1)
        self.assertEqual(s.state, BlinkState.OPEN)
        self.assertEqual(s.blink_count, 0)

        # Reopen after single noise frame -> no blink counted
        s = detector.update(0.30, timestamp=0.2)
        self.assertEqual(s.state, BlinkState.OPEN)
        self.assertEqual(s.blink_count, 0)

        # Two consecutive low frames -> transitions to CLOSED
        detector.update(0.18, timestamp=1.0)
        s = detector.update(0.17, timestamp=1.05)
        self.assertEqual(s.state, BlinkState.CLOSED)
        self.assertTrue(s.eyes_closed)
        self.assertEqual(s.blink_count, 0)

        # Reopening increments blink_count once
        s = detector.update(0.28, timestamp=1.15)
        self.assertEqual(s.state, BlinkState.OPEN)
        self.assertFalse(s.eyes_closed)
        self.assertTrue(s.blink_detected_this_frame)
        self.assertEqual(s.blink_count, 1)

    def test_prolonged_closure_not_counted_as_multiple_blinks(self) -> None:
        detector = BlinkDetector(
            ear_threshold=0.23,
            min_closed_frames=2,
            prolonged_closure_sec=0.8,
        )
        detector.update(0.30, timestamp=0.0)

        # Keep eyes closed for 2.0 seconds across 20 frames
        last_status = None
        for i in range(1, 21):
            last_status = detector.update(0.15, timestamp=i * 0.1)

        self.assertIsNotNone(last_status)
        self.assertEqual(last_status.state, BlinkState.CLOSED)  # type: ignore[union-attr]
        self.assertTrue(last_status.prolonged_closure)  # type: ignore[union-attr]
        self.assertEqual(last_status.blink_count, 0)  # type: ignore[union-attr]

        # Reopen at t=2.1 -> counted as exactly ONE blink
        reopen = detector.update(0.31, timestamp=2.1)
        self.assertEqual(reopen.state, BlinkState.OPEN)
        self.assertEqual(reopen.blink_count, 1)

    def test_blink_rate_sliding_window(self) -> None:
        detector = BlinkDetector(
            ear_threshold=0.23,
            min_closed_frames=1,
            rate_window_sec=10.0,
            min_rate_elapsed_sec=1.0,
        )
        detector.update(0.30, timestamp=0.0)

        # Perform 3 blinks at t=2.0, t=5.0, t=8.0
        for t in (2.0, 5.0, 8.0):
            detector.update(0.15, timestamp=t - 0.1)
            status = detector.update(0.30, timestamp=t)

        # At t=10.0 (10s window contains all 3 blinks) -> 3 * (60/10) = 18.0 bpm
        status_10 = detector.update(0.30, timestamp=10.0)
        self.assertAlmostEqual(status_10.blink_rate_bpm, 18.0, places=4)

        # At t=13.0, blink at t=2.0 drops out of [3.0, 13.0] window -> 2 blinks -> 12.0 bpm
        status_13 = detector.update(0.30, timestamp=13.0)
        self.assertAlmostEqual(status_13.blink_rate_bpm, 12.0, places=4)

    def test_missing_face_does_not_fabricate_blinks(self) -> None:
        detector = BlinkDetector(ear_threshold=0.23, min_closed_frames=2)
        detector.update(0.30, timestamp=0.0)
        detector.update(0.15, timestamp=0.1)
        detector.update(0.15, timestamp=0.2)
        self.assertEqual(detector.state, BlinkState.CLOSED)

        # Face disappears -> resets to OPEN without incrementing blink_count
        s = detector.update(None, timestamp=0.3)
        self.assertEqual(s.state, BlinkState.OPEN)
        self.assertEqual(s.blink_count, 0)


class TestPERCLOSCalculator(unittest.TestCase):
    """Tests for sliding-window PERCLOS calculation and missing-face handling."""

    def test_perclos_window_calculation(self) -> None:
        calc = PERCLOSCalculator(window_sec=10.0, ear_threshold=0.23)

        # 10 frames at 1s intervals: 3 closed, 7 open -> 30.0%
        ears = [0.30, 0.18, 0.30, 0.19, 0.30, 0.30, 0.16, 0.30, 0.30, 0.30]
        status = None
        for t, ear in enumerate(ears):
            status = calc.update(ear, timestamp=float(t))

        self.assertIsNotNone(status)
        self.assertAlmostEqual(status.perclos_pct, 30.0, places=4)  # type: ignore[union-attr]
        self.assertEqual(status.valid_frames, 10)  # type: ignore[union-attr]
        self.assertAlmostEqual(status.face_present_pct, 100.0, places=4)  # type: ignore[union-attr]

    def test_perclos_handles_missing_faces(self) -> None:
        calc = PERCLOSCalculator(window_sec=10.0, ear_threshold=0.23)

        # 2 valid open, 2 valid closed, 4 missing face frames -> PERCLOS = 2/4 = 50%, coverage = 50%
        samples = [0.30, 0.18, None, None, 0.30, 0.18, None, None]
        status = None
        for t, ear in enumerate(samples):
            status = calc.update(ear, timestamp=float(t))

        self.assertIsNotNone(status)
        self.assertAlmostEqual(status.perclos_pct, 50.0, places=4)  # type: ignore[union-attr]
        self.assertAlmostEqual(status.face_present_pct, 50.0, places=4)  # type: ignore[union-attr]

    def test_perclos_all_missing_returns_zero(self) -> None:
        calc = PERCLOSCalculator(window_sec=10.0, ear_threshold=0.23)
        s = calc.update(None, timestamp=1.0)
        self.assertEqual(s.perclos_pct, 0.0)
        self.assertEqual(s.valid_frames, 0)
        self.assertEqual(s.face_present_pct, 0.0)


if __name__ == "__main__":
    unittest.main()
