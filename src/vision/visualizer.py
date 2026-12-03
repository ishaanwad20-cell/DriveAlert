"""Real-time OpenCV visualization overlay for DriveAlert Module 2."""

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from src.vision.blink_detector import BlinkStatus
from src.vision.config import VisionConfig
from src.vision.face_detector import FaceLandmarkResult, extract_landmark_subset
from src.vision.head_pose import HeadPoseEstimator, HeadPoseResult
from src.vision.metrics import YawnStatus
from src.vision.perclos import PERCLOSStatus

COLOR_GREEN = (70, 210, 90)
COLOR_AMBER = (0, 195, 255)
COLOR_RED = (60, 75, 240)
COLOR_CYAN = (235, 200, 50)
COLOR_WHITE = (245, 245, 245)
COLOR_MUTED = (185, 185, 185)
COLOR_DARK = (25, 25, 25)


@dataclass
class FrameVisualizationData:
    """Aggregated per-frame outputs rendered by VisionVisualizer."""

    fps: float
    face_result: FaceLandmarkResult
    left_ear: Optional[float]
    right_ear: Optional[float]
    avg_ear: Optional[float]
    yawn_status: YawnStatus
    blink_status: BlinkStatus
    perclos_status: PERCLOSStatus
    head_pose: HeadPoseResult


class VisionVisualizer:
    """Draws landmarks, bounding box, head-pose axes, and metrics HUD onto frames."""

    def __init__(self, config: VisionConfig) -> None:
        self.config = config

    def _draw_landmarks_and_box(
        self,
        frame: np.ndarray,
        data: FrameVisualizationData,
    ) -> None:
        face = data.face_result
        if not face.detected or face.landmarks_px is None:
            return

        disp = self.config.display
        pts = face.landmarks_px

        if disp.show_bounding_box and face.bbox is not None:
            x1, y1, x2, y2 = face.bbox
            box_color = (
                COLOR_RED
                if data.blink_status.prolonged_closure
                else COLOR_GREEN
            )
            cv2.rectangle(frame, (x1, y1), (x2, y2), box_color, 2)

        if disp.show_all_landmarks:
            for pt in pts:
                cv2.circle(frame, (int(round(pt[0])), int(round(pt[1]))), 1, COLOR_MUTED, -1)

        if disp.show_eye_landmarks:
            eye_color = COLOR_AMBER if data.blink_status.eyes_closed else COLOR_CYAN
            for indices in (
                self.config.ear.left_eye_indices,
                self.config.ear.right_eye_indices,
            ):
                eye_pts = extract_landmark_subset(pts, indices)
                if eye_pts is not None:
                    for x, y in eye_pts:
                        cv2.circle(frame, (int(round(x)), int(round(y))), 2, eye_color, -1)

        if disp.show_mouth_landmarks:
            mouth_pts = extract_landmark_subset(pts, self.config.mar.mouth_indices)
            if mouth_pts is not None:
                mouth_color = (
                    COLOR_RED
                    if data.yawn_status.possible_yawn
                    else COLOR_CYAN
                )
                for x, y in mouth_pts:
                    cv2.circle(frame, (int(round(x)), int(round(y))), 2, mouth_color, -1)

        if disp.show_head_pose_axes and data.head_pose.valid:
            self._draw_pose_axes(frame, pts, data.head_pose)

    @staticmethod
    def _draw_pose_axes(
        frame: np.ndarray,
        landmarks_px: np.ndarray,
        head_pose: HeadPoseResult,
    ) -> None:
        if head_pose.rvec is None or head_pose.tvec is None:
            return
        h, w = frame.shape[:2]
        cam_matrix = HeadPoseEstimator._build_camera_matrix(w, h)
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)
        axis_len = 60.0
        axis_points = np.array(
            [
                [0.0, 0.0, 0.0],
                [axis_len, 0.0, 0.0],
                [0.0, axis_len, 0.0],
                [0.0, 0.0, -axis_len],
            ],
            dtype=np.float64,
        )
        projected, _ = cv2.projectPoints(
            axis_points, head_pose.rvec, head_pose.tvec, cam_matrix, dist_coeffs
        )
        pts = projected.reshape(-1, 2)
        if not np.all(np.isfinite(pts)):
            return
        nose_pt = (int(round(landmarks_px[1, 0])), int(round(landmarks_px[1, 1])))
        x_pt = (int(round(pts[1, 0])), int(round(pts[1, 1])))
        y_pt = (int(round(pts[2, 0])), int(round(pts[2, 1])))
        z_pt = (int(round(pts[3, 0])), int(round(pts[3, 1])))

        cv2.line(frame, nose_pt, x_pt, (60, 60, 240), 2)   # X - red
        cv2.line(frame, nose_pt, y_pt, (60, 220, 60), 2)   # Y - green
        cv2.line(frame, nose_pt, z_pt, (240, 140, 40), 2)  # Z - blue

    def _pose_is_elevated(self, head_pose: HeadPoseResult) -> bool:
        if not head_pose.valid or head_pose.pitch is None or head_pose.yaw is None or head_pose.roll is None:
            return False
        hp = self.config.head_pose
        return (
            abs(head_pose.pitch) >= hp.pitch_warning_deg
            or abs(head_pose.yaw) >= hp.yaw_warning_deg
            or abs(head_pose.roll) >= hp.roll_warning_deg
        )

    def _draw_metrics_panel(
        self,
        frame: np.ndarray,
        data: FrameVisualizationData,
    ) -> None:
        if not self.config.display.show_metrics_panel:
            return

        h, w = frame.shape[:2]
        panel_w = min(430, max(280, w - 20))
        panel_h = min(335, max(240, h - 20))
        x0, y0 = 12, 12

        overlay = frame.copy()
        cv2.rectangle(overlay, (x0, y0), (x0 + panel_w, y0 + panel_h), COLOR_DARK, -1)
        alpha = self.config.display.panel_opacity
        cv2.addWeighted(overlay, alpha, frame, 1.0 - alpha, 0, frame)

        face_ok = data.face_result.detected
        ear_low = data.avg_ear is not None and data.avg_ear < self.config.ear.threshold
        perclos_high = data.perclos_status.perclos_pct >= self.config.perclos.warning_threshold_pct
        pose_elevated = self._pose_is_elevated(data.head_pose)
        prolonged_eye = data.blink_status.prolonged_closure
        yawn_flag = data.yawn_status.possible_yawn

        lines: list[tuple[str, tuple[int, int, int]]] = []
        lines.append(("DriveAlert CV Monitor (Indicators Only)", COLOR_WHITE))
        lines.append(
            (
                f"Face: {'Detected' if face_ok else 'No Face Detected'}  |  FPS: {data.fps:.1f}",
                COLOR_GREEN if face_ok else COLOR_AMBER,
            )
        )

        if data.avg_ear is not None and data.left_ear is not None and data.right_ear is not None:
            ear_text = (
                f"EAR Avg: {data.avg_ear:.3f} (L:{data.left_ear:.2f} R:{data.right_ear:.2f})"
            )
            ear_color = COLOR_RED if prolonged_eye else (COLOR_AMBER if ear_low else COLOR_GREEN)
        else:
            ear_text = "EAR: N/A"
            ear_color = COLOR_MUTED
        lines.append((ear_text, ear_color))

        if data.yawn_status.mar is not None:
            yawn_label = "Possible Yawn" if yawn_flag else "Normal"
            mar_text = f"MAR: {data.yawn_status.mar:.3f}  |  {yawn_label} ({data.yawn_status.yawn_count})"
            mar_color = COLOR_RED if yawn_flag else (COLOR_AMBER if data.yawn_status.mouth_open else COLOR_GREEN)
        else:
            mar_text = f"MAR: N/A  |  Yawns: {data.yawn_status.yawn_count}"
            mar_color = COLOR_MUTED
        lines.append((mar_text, mar_color))

        blink_text = (
            f"Blinks: {data.blink_status.blink_count}  |  "
            f"Rate: {data.blink_status.blink_rate_bpm:.1f} /min"
        )
        lines.append((blink_text, COLOR_WHITE))

        perclos_text = (
            f"PERCLOS ({int(self.config.perclos.window_sec)}s): "
            f"{data.perclos_status.perclos_pct:.1f}%  "
            f"(FaceCov: {data.perclos_status.face_present_pct:.0f}%)"
        )
        lines.append((perclos_text, COLOR_RED if perclos_high else COLOR_GREEN))

        if data.head_pose.valid and data.head_pose.pitch is not None:
            pose_text = (
                f"Pose P:{data.head_pose.pitch:+.1f}  "
                f"Y:{data.head_pose.yaw:+.1f}  R:{data.head_pose.roll:+.1f} deg"
            )
            pose_color = COLOR_AMBER if pose_elevated else COLOR_GREEN
        else:
            pose_text = f"Pose: Unavailable ({data.head_pose.reason})"
            pose_color = COLOR_MUTED
        lines.append((pose_text, pose_color))

        # Overall indicator summary (behavioral signals only, not drowsiness diagnosis)
        concerns = []
        if prolonged_eye:
            concerns.append("Prolonged Eye Closure")
        if perclos_high:
            concerns.append("Elevated PERCLOS")
        if yawn_flag:
            concerns.append("Possible Yawn")
        if pose_elevated:
            concerns.append("Off-Center Head Pose")

        if not face_ok:
            status_text = "Status: Waiting for face detection"
            status_color = COLOR_AMBER
        elif concerns:
            status_text = "Indicators: " + ", ".join(concerns)
            status_color = COLOR_RED if (prolonged_eye or perclos_high or yawn_flag) else COLOR_AMBER
        else:
            status_text = "Indicators: Normal range"
            status_color = COLOR_GREEN

        lines.append((status_text, status_color))
        lines.append(("Controls: Press Q to quit", COLOR_MUTED))

        font = cv2.FONT_HERSHEY_SIMPLEX
        y_cursor = y0 + 28
        for idx, (text, color) in enumerate(lines):
            scale = 0.54 if idx == 0 else 0.48
            thickness = 2 if idx == 0 else 1
            cv2.putText(frame, text, (x0 + 12, y_cursor), font, scale, color, thickness, cv2.LINE_AA)
            y_cursor += 32 if idx == 0 else 28

    def render(self, frame: np.ndarray, data: FrameVisualizationData) -> np.ndarray:
        """Render landmarks and metrics HUD onto a copy of the frame."""
        canvas = frame.copy()
        self._draw_landmarks_and_box(canvas, data)
        self._draw_metrics_panel(canvas, data)
        return canvas
