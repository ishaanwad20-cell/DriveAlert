"""End-to-end real-time computer vision pipeline for DriveAlert Module 2."""

import time
from typing import Optional

import cv2
import numpy as np

from src.vision.blink_detector import BlinkDetector, BlinkStatus
from src.vision.config import VisionConfig, load_vision_config
from src.vision.face_detector import (
    FaceLandmarkDetector,
    FaceLandmarkResult,
    extract_landmark_subset,
)
from src.vision.head_pose import HeadPoseEstimator, HeadPoseResult
from src.vision.metrics import YawnDetector, YawnStatus, compute_ear, compute_mar
from src.vision.perclos import PERCLOSCalculator, PERCLOSStatus
from src.vision.visualizer import FrameVisualizationData, VisionVisualizer
from src.vision.webcam import WebcamCapture


class DriverVisionMonitor:
    """Orchestrates webcam capture, facial analysis, and live visualization."""

    def __init__(self, config: Optional[VisionConfig] = None) -> None:
        self.config = config or load_vision_config()
        self.webcam = WebcamCapture(self.config.camera)
        self.detector = FaceLandmarkDetector(self.config.detector)
        self.blink_detector = BlinkDetector(
            ear_threshold=self.config.blink.ear_threshold,
            min_closed_frames=self.config.blink.min_closed_frames,
            rate_window_sec=self.config.blink.rate_window_sec,
            min_rate_elapsed_sec=self.config.blink.min_rate_elapsed_sec,
            prolonged_closure_sec=self.config.blink.prolonged_closure_sec,
        )
        self.yawn_detector = YawnDetector(
            mar_threshold=self.config.mar.threshold,
            min_duration_sec=self.config.mar.yawn_min_duration_sec,
        )
        self.perclos = PERCLOSCalculator(
            window_sec=self.config.perclos.window_sec,
            ear_threshold=self.config.perclos.ear_threshold,
        )
        self.head_pose = HeadPoseEstimator(self.config.head_pose)
        self.visualizer = VisionVisualizer(self.config)

    def process_frame(
        self,
        frame_bgr: np.ndarray,
        fps: float,
        timestamp_sec: Optional[float] = None,
    ) -> FrameVisualizationData:
        """Run facial landmark extraction and compute all behavioral indicators for one frame."""
        now = time.monotonic() if timestamp_sec is None else timestamp_sec
        timestamp_ms = int(now * 1000)

        face_result: FaceLandmarkResult = self.detector.detect(frame_bgr, timestamp_ms)
        left_ear: Optional[float] = None
        right_ear: Optional[float] = None
        avg_ear: Optional[float] = None
        mar: Optional[float] = None

        if face_result.detected and face_result.landmarks_px is not None:
            left_pts = extract_landmark_subset(
                face_result.landmarks_px, self.config.ear.left_eye_indices
            )
            right_pts = extract_landmark_subset(
                face_result.landmarks_px, self.config.ear.right_eye_indices
            )
            mouth_pts = extract_landmark_subset(
                face_result.landmarks_px, self.config.mar.mouth_indices
            )

            try:
                if left_pts is not None:
                    left_ear = compute_ear(left_pts)
                if right_pts is not None:
                    right_ear = compute_ear(right_pts)
                if left_ear is not None and right_ear is not None:
                    avg_ear = (left_ear + right_ear) / 2.0
            except ValueError:
                left_ear = None
                right_ear = None
                avg_ear = None

            try:
                if mouth_pts is not None:
                    mar = compute_mar(mouth_pts)
            except ValueError:
                mar = None

            h, w = frame_bgr.shape[:2]
            pose_result: HeadPoseResult = self.head_pose.estimate(
                face_result.landmarks_px, w, h
            )
        else:
            pose_result = HeadPoseResult(valid=False, reason="No face detected")

        yawn_status: YawnStatus = self.yawn_detector.update(mar, now)
        blink_status: BlinkStatus = self.blink_detector.update(avg_ear, now)
        perclos_status: PERCLOSStatus = self.perclos.update(avg_ear, now)

        return FrameVisualizationData(
            fps=fps,
            face_result=face_result,
            left_ear=left_ear,
            right_ear=right_ear,
            avg_ear=avg_ear,
            yawn_status=yawn_status,
            blink_status=blink_status,
            perclos_status=perclos_status,
            head_pose=pose_result,
        )

    def run(
        self,
        max_frames: Optional[int] = None,
        display: bool = True,
    ) -> int:
        """Run the live webcam loop until Q is pressed or max_frames is reached.

        Returns the number of processed frames.
        """
        processed_frames = 0
        window_name = self.config.display.window_name

        try:
            self.webcam.open()
            while True:
                frame, fps = self.webcam.read()
                now = time.monotonic()
                data = self.process_frame(frame, fps=fps, timestamp_sec=now)
                processed_frames += 1

                if display:
                    rendered = self.visualizer.render(frame, data)
                    cv2.imshow(window_name, rendered)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), ord("Q")):
                        break
                    if cv2.getWindowProperty(window_name, cv2.WND_PROP_VISIBLE) < 1:
                        break

                if max_frames is not None and processed_frames >= max_frames:
                    break
        finally:
            self.webcam.release()
            self.detector.close()
            if display:
                cv2.destroyAllWindows()

        return processed_frames
