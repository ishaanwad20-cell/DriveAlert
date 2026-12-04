"""Thread-safe live camera & video-replay behavioral worker reusing Module 2."""

from datetime import datetime, timezone
import logging
from pathlib import Path
import queue
import threading
import time
from typing import Any, Optional, Protocol, Tuple

import cv2
import numpy as np

from src.realtime.buffers import VisionRollingBuffer
from src.realtime.config import CameraRealtimeConfig, ReplayRealtimeConfig
from src.realtime.types import SensorHealthStatus, StreamStatus, VisionObservation
from src.vision.blink_detector import BlinkDetector
from src.vision.config import VisionConfig, load_vision_config
from src.vision.face_detector import (
    FaceLandmarkDetector,
    FaceLandmarkResult,
    extract_landmark_subset,
)
from src.vision.head_pose import HeadPoseEstimator, HeadPoseResult
from src.vision.metrics import YawnDetector, compute_ear, compute_mar
from src.vision.perclos import PERCLOSCalculator
from src.vision.visualizer import FrameVisualizationData
from src.vision.webcam import WebcamCapture, WebcamError

logger = logging.getLogger(__name__)


class FrameSource(Protocol):
    """Minimal frame source protocol implemented by WebcamCapture and VideoReplaySource."""

    def open(self) -> None: ...
    def read(self) -> Tuple[np.ndarray, float]: ...
    def release(self) -> None: ...


class VideoReplaySource:
    """Deterministic video-file frame source for testing Module 6 without physical webcam."""

    def __init__(
        self,
        video_path: str,
        *,
        playback_speed: float = 1.0,
        loop: bool = False,
        target_fps_override: Optional[float] = None,
    ) -> None:
        self.video_path = Path(video_path)
        self.playback_speed = float(playback_speed)
        self.loop = bool(loop)
        self.target_fps_override = target_fps_override
        self._cap: Optional[cv2.VideoCapture] = None
        self._fps: float = 30.0
        self._last_read_monotonic: Optional[float] = None
        self._anchor_mono: float = 0.0
        self._frame_idx: int = 0
        self.last_frame_monotonic_sec: Optional[float] = None

    def open(self) -> None:
        if not self.video_path.exists():
            raise WebcamError(f"Replay video not found: {self.video_path}")
        cap = cv2.VideoCapture(str(self.video_path))
        if not cap.isOpened():
            cap.release()
            raise WebcamError(f"Unable to open replay video: {self.video_path}")
        native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._fps = (
            float(self.target_fps_override)
            if self.target_fps_override and self.target_fps_override > 0.0
            else (native_fps if native_fps > 0.0 else 30.0)
        )
        self._cap = cap
        self._last_read_monotonic = None
        self._anchor_mono = time.monotonic()
        self._frame_idx = 0
        self.last_frame_monotonic_sec = None

    def read(self) -> Tuple[np.ndarray, float]:
        if self._cap is None or not self._cap.isOpened():
            raise WebcamError("VideoReplaySource is not opened.")

        if self.playback_speed > 0.0:
            target_mono = self._anchor_mono + ((self._frame_idx / self._fps) / self.playback_speed)
            now = time.monotonic()
            if target_mono > now:
                time.sleep(min(target_mono - now, 1.0))

        ret, frame = self._cap.read()
        if (not ret or frame is None) and self.loop:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = self._cap.read()
        if not ret or frame is None or frame.size == 0:
            raise EOFError("End of replay video reached.")

        self.last_frame_monotonic_sec = self._anchor_mono + (self._frame_idx / self._fps)
        self._frame_idx += 1
        self._last_read_monotonic = time.monotonic()
        return frame, self._fps

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def _apply_clahe_bgr(frame_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)


class CameraWorker:
    """Acquires camera frames in a dedicated thread and emits timestamped VisionObservations."""

    def __init__(
        self,
        cam_cfg: CameraRealtimeConfig,
        vision_cfg: Optional[VisionConfig] = None,
        buffer: Optional[VisionRollingBuffer] = None,
        *,
        replay_cfg: Optional[ReplayRealtimeConfig] = None,
        frame_source: Optional[FrameSource] = None,
        detector: Optional[Any] = None,
    ) -> None:
        self.cam_cfg = cam_cfg
        self.vision_cfg = vision_cfg or load_vision_config()
        self.replay_cfg = replay_cfg or ReplayRealtimeConfig()
        self.buffer = buffer or VisionRollingBuffer()

        # Align Module 2 camera settings with runtime camera config without mutating YAML on disk
        self.vision_cfg.camera.index = cam_cfg.index
        self.vision_cfg.camera.backend = cam_cfg.backend
        self.vision_cfg.camera.width = cam_cfg.width
        self.vision_cfg.camera.height = cam_cfg.height
        self.vision_cfg.camera.fps = cam_cfg.fps
        self.vision_cfg.camera.flip_horizontal = cam_cfg.flip_horizontal

        self._external_source = frame_source
        self._external_detector = detector
        self._detector: Optional[Any] = detector
        self._source: Optional[FrameSource] = None

        self.blink_detector = BlinkDetector(
            ear_threshold=self.vision_cfg.blink.ear_threshold,
            min_closed_frames=self.vision_cfg.blink.min_closed_frames,
            rate_window_sec=self.vision_cfg.blink.rate_window_sec,
            min_rate_elapsed_sec=self.vision_cfg.blink.min_rate_elapsed_sec,
            prolonged_closure_sec=self.vision_cfg.blink.prolonged_closure_sec,
        )
        self.yawn_detector = YawnDetector(
            mar_threshold=self.vision_cfg.mar.threshold,
            min_duration_sec=self.vision_cfg.mar.yawn_min_duration_sec,
        )
        self.perclos = PERCLOSCalculator(
            window_sec=self.vision_cfg.perclos.window_sec,
            ear_threshold=self.vision_cfg.perclos.ear_threshold,
        )
        self.head_pose = HeadPoseEstimator(self.vision_cfg.head_pose)

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._status_lock = threading.RLock()
        self._status = StreamStatus(
            enabled=cam_cfg.enabled,
            connected=False,
            health=(
                SensorHealthStatus.UNAVAILABLE
                if cam_cfg.enabled
                else SensorHealthStatus.UNAVAILABLE
            ),
        )
        self.preview_queue: "queue.Queue[Tuple[np.ndarray, FrameVisualizationData, VisionObservation]]" = queue.Queue(
            maxsize=max(1, cam_cfg.queue_maxsize)
        )
        self._prev_yawn_count: int = 0
        self._frame_counter: int = 0
        self._base_monotonic: Optional[float] = None

    def _build_source(self) -> FrameSource:
        if self._external_source is not None:
            return self._external_source
        if self.cam_cfg.source_mode == "video_replay":
            if not self.replay_cfg.video_path:
                raise WebcamError(
                    "camera.source_mode='video_replay' requires replay.video_path to be set."
                )
            return VideoReplaySource(
                self.replay_cfg.video_path,
                playback_speed=self.replay_cfg.playback_speed,
                loop=self.replay_cfg.loop,
            )
        return WebcamCapture(self.vision_cfg.camera)

    def _ensure_detector(self) -> Any:
        if self._detector is None:
            self._detector = FaceLandmarkDetector(self.vision_cfg.detector)
        return self._detector

    def process_single_frame(
        self,
        frame_bgr: np.ndarray,
        fps: float,
        timestamp_monotonic_sec: Optional[float] = None,
    ) -> Tuple[VisionObservation, FrameVisualizationData]:
        """Process one BGR frame with Module 2 components and push into VisionRollingBuffer."""
        now_mono = time.monotonic() if timestamp_monotonic_sec is None else float(timestamp_monotonic_sec)
        if self._base_monotonic is None:
            self._base_monotonic = now_mono
        wall_iso = datetime.now(timezone.utc).isoformat()
        ts_ms = max(1, int(round((now_mono - self._base_monotonic) * 1000.0)) + 1)

        detector = self._ensure_detector()
        clahe_used = False
        face_res: FaceLandmarkResult = detector.detect(frame_bgr, ts_ms)
        if not face_res.detected and self.cam_cfg.use_clahe_fallback:
            clahe_frame = _apply_clahe_bgr(frame_bgr)
            face_res = detector.detect(clahe_frame, ts_ms)
            if face_res.detected:
                clahe_used = True

        left_ear: Optional[float] = None
        right_ear: Optional[float] = None
        avg_ear: Optional[float] = None
        mar: Optional[float] = None

        if face_res.detected and face_res.landmarks_px is not None:
            left_pts = extract_landmark_subset(
                face_res.landmarks_px, self.vision_cfg.ear.left_eye_indices
            )
            right_pts = extract_landmark_subset(
                face_res.landmarks_px, self.vision_cfg.ear.right_eye_indices
            )
            mouth_pts = extract_landmark_subset(
                face_res.landmarks_px, self.vision_cfg.mar.mouth_indices
            )
            try:
                if left_pts is not None:
                    left_ear = compute_ear(left_pts)
                if right_pts is not None:
                    right_ear = compute_ear(right_pts)
                if left_ear is not None and right_ear is not None:
                    avg_ear = 0.5 * (left_ear + right_ear)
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
            pose_res: HeadPoseResult = self.head_pose.estimate(face_res.landmarks_px, w, h)
        else:
            pose_res = HeadPoseResult(valid=False, reason="No face detected")

        yawn_status = self.yawn_detector.update(mar, now_mono)
        blink_status = self.blink_detector.update(avg_ear, now_mono)
        perclos_status = self.perclos.update(avg_ear, now_mono)

        yawn_edge = yawn_status.yawn_count > self._prev_yawn_count
        if yawn_edge:
            self._prev_yawn_count = yawn_status.yawn_count

        self._frame_counter += 1
        obs = VisionObservation(
            monotonic_sec=now_mono,
            wall_time_iso=wall_iso,
            frame_index=self._frame_counter,
            fps=float(fps),
            face_detected=bool(face_res.detected),
            avg_ear=float(avg_ear) if avg_ear is not None else None,
            mar=float(mar) if mar is not None else None,
            blink_detected_this_frame=bool(blink_status.blink_detected_this_frame),
            prolonged_closure=bool(blink_status.prolonged_closure),
            yawn_detected_this_frame=bool(yawn_edge),
            pose_valid=bool(pose_res.valid),
            pose_pitch=float(pose_res.pitch) if pose_res.valid and pose_res.pitch is not None else None,
            pose_yaw=float(pose_res.yaw) if pose_res.valid and pose_res.yaw is not None else None,
            pose_roll=float(pose_res.roll) if pose_res.valid and pose_res.roll is not None else None,
            blink_count_total=int(blink_status.blink_count),
            yawn_count_total=int(yawn_status.yawn_count),
            rolling_perclos_pct=float(perclos_status.perclos_pct),
            rolling_blink_rate_bpm=float(blink_status.blink_rate_bpm),
            face_count_raw=1 if face_res.detected else 0,
            clahe_used=clahe_used,
        )
        self.buffer.append(obs)

        vis_data = FrameVisualizationData(
            fps=float(fps),
            face_result=face_res,
            left_ear=left_ear,
            right_ear=right_ear,
            avg_ear=avg_ear,
            yawn_status=yawn_status,
            blink_status=blink_status,
            perclos_status=perclos_status,
            head_pose=pose_res,
        )

        with self._status_lock:
            self._status.connected = True
            self._status.health = (
                SensorHealthStatus.GOOD
                if perclos_status.face_present_pct >= 70.0
                else SensorHealthStatus.DEGRADED
            )
            self._status.last_monotonic_sec = now_mono
            self._status.last_wall_time_iso = wall_iso
            self._status.sample_or_frame_count = self._frame_counter
            self._status.measured_rate_hz = float(fps)
            self._status.last_error = None

        return obs, vis_data

    def _enqueue_preview(
        self, frame: np.ndarray, vis_data: FrameVisualizationData, obs: VisionObservation
    ) -> None:
        if self.preview_queue.full():
            try:
                self.preview_queue.get_nowait()
            except queue.Empty:
                pass
        try:
            self.preview_queue.put_nowait((frame, vis_data, obs))
        except queue.Full:
            pass

    def _run_loop(self) -> None:
        consecutive_failures = 0
        while not self._stop_event.is_set():
            try:
                if self._source is None:
                    src = self._build_source()
                    src.open()
                    self._source = src
                    consecutive_failures = 0
                    with self._status_lock:
                        self._status.connected = True
                        self._status.last_error = None

                frame, fps = self._source.read()
                src_ts = getattr(self._source, "last_frame_monotonic_sec", None)
                obs, vis_data = self.process_single_frame(
                    frame, fps=fps, timestamp_monotonic_sec=src_ts
                )
                self._enqueue_preview(frame, vis_data, obs)
                consecutive_failures = 0
            except EOFError:
                logger.info("Camera replay reached end of video.")
                with self._status_lock:
                    self._status.connected = False
                    self._status.health = SensorHealthStatus.UNAVAILABLE
                    self._status.last_error = "Replay video completed (EOF)"
                self._release_source()
                break
            except Exception as exc:
                consecutive_failures += 1
                with self._status_lock:
                    self._status.connected = False
                    self._status.health = SensorHealthStatus.UNAVAILABLE
                    self._status.last_error = str(exc)
                logger.warning("Camera acquisition error (%d): %s", consecutive_failures, exc)
                self._release_source()
                if self._stop_event.wait(self.cam_cfg.reconnect_interval_sec):
                    break

        self._release_source()
        self.close_detector()

    def _release_source(self) -> None:
        if self._source is not None:
            try:
                self._source.release()
            except Exception:
                pass
            self._source = None

    def close_detector(self) -> None:
        """Close internal MediaPipe detector if owned by this worker."""
        if self._detector is not None and self._external_detector is None:
            try:
                self._detector.close()
            except Exception:
                pass
            self._detector = None

    def start(self) -> None:
        """Start background camera thread (no-op if disabled)."""
        if not self.cam_cfg.enabled:
            with self._status_lock:
                self._status.enabled = False
                self._status.connected = False
                self._status.health = SensorHealthStatus.UNAVAILABLE
                self._status.last_error = "Camera disabled by configuration"
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="DriveAlert-CameraWorker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout_sec: float = 3.0) -> None:
        """Signal camera worker shutdown cleanly and release resources."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_sec)
        self._release_source()
        self.close_detector()

    def get_status(self) -> StreamStatus:
        """Return a thread-safe snapshot of camera connectivity and health."""
        with self._status_lock:
            return StreamStatus(
                enabled=self._status.enabled,
                connected=self._status.connected,
                health=self._status.health,
                last_monotonic_sec=self._status.last_monotonic_sec,
                last_wall_time_iso=self._status.last_wall_time_iso,
                sample_or_frame_count=self._status.sample_or_frame_count,
                measured_rate_hz=self._status.measured_rate_hz,
                last_error=self._status.last_error,
            )
