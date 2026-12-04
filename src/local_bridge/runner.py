"""Coordinator bridging local browser camera frames into Module 6, 7, and 9."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from src.backend.integrations import BackendHTTPClient, BackendTelemetryPublisher
from src.decision.engine import FatigueDecisionEngine
from src.inference import DriveAlertPredictor
from src.local_bridge.config import LocalBridgeConfig, load_local_bridge_config
from src.local_bridge.frame_queue import BoundedCameraFrameQueue
from src.local_bridge.security import EphemeralPairingManager
from src.local_bridge.server import LocalCameraBridgeServer
from src.local_bridge.source_adapter import BridgeFrameSource
from src.realtime.buffers import VisionRollingBuffer
from src.realtime.camera_worker import CameraWorker
from src.realtime.config import load_realtime_config
from src.realtime.ecg_worker import ECGWorker
from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import VisionObservation


logger = logging.getLogger(__name__)


class LocalBridgeSessionRunner:
    """Connects LocalCameraBridgeServer -> Module 6 -> Module 7 -> Module 9 (derived telemetry only)."""

    def __init__(
        self,
        bridge_cfg: Optional[LocalBridgeConfig] = None,
        *,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
        session_id: Optional[str] = None,
        backend_http_client: Optional[Any] = None,
        enable_backend_publishing: bool = True,
        ecg_worker: Optional[ECGWorker] = None,
        predictor: Optional[DriveAlertPredictor] = None,
        start_monotonic_sec: Optional[float] = None,
        model_id_override: Optional[str] = None,
    ) -> None:
        self.bridge_cfg = bridge_cfg or load_local_bridge_config()
        self.driver_id = driver_id
        self.device_id = device_id
        self.session_id = session_id

        self.rt_cfg = load_realtime_config(
            self.bridge_cfg.pipeline.realtime_config_path
        )
        # Configure runtime camera & ECG without modifying configs on disk
        self.rt_cfg.camera.enabled = True
        self.rt_cfg.camera.width = self.bridge_cfg.stream.max_width
        self.rt_cfg.camera.height = self.bridge_cfg.stream.max_height
        self.rt_cfg.camera.fps = int(round(self.bridge_cfg.stream.target_fps))
        self.rt_cfg.ecg.enabled = (
            True if ecg_worker is not None else self.bridge_cfg.pipeline.ecg_enabled
        )
        if model_id_override is not None:
            self.rt_cfg.inference.model_id = model_id_override

        self.frame_queue = BoundedCameraFrameQueue(
            maxsize=self.bridge_cfg.stream.queue_maxsize,
            stale_frame_age_sec=self.bridge_cfg.stream.stale_frame_age_sec,
        )
        self.source_adapter = BridgeFrameSource(
            self.frame_queue,
            read_timeout_sec=self.bridge_cfg.stream.frame_read_timeout_sec,
            fallback_fps=self.bridge_cfg.stream.target_fps,
        )
        self.pairing = EphemeralPairingManager(
            token_ttl_sec=self.bridge_cfg.pairing.token_ttl_sec
        )

        self._shared_vision_buffer = VisionRollingBuffer(
            retention_sec=self.rt_cfg.windowing.vision_buffer_sec,
            max_entries=self.rt_cfg.windowing.vision_max_entries,
        )
        self.camera_worker = CameraWorker(
            self.rt_cfg.camera,
            buffer=self._shared_vision_buffer,
            replay_cfg=self.rt_cfg.replay,
            frame_source=self.source_adapter,
        )
        self.pipeline = RealtimePipeline(
            self.rt_cfg,
            camera_worker=self.camera_worker,
            ecg_worker=ecg_worker,
            predictor=predictor,
            start_monotonic_sec=start_monotonic_sec,
        )
        self.decision_engine = FatigueDecisionEngine(
            self.bridge_cfg.pipeline.decision_config_path,
            session_id=session_id,
        )

        self.pipeline.register_callback(self.decision_engine.as_callback())

        self._http_client: Optional[BackendHTTPClient] = None
        self._publisher: Optional[BackendTelemetryPublisher] = None
        if enable_backend_publishing and (
            backend_http_client is not None
            or self.bridge_cfg.pipeline.backend_base_url
        ):
            self._http_client = BackendHTTPClient(
                base_url=self.bridge_cfg.pipeline.backend_base_url,
                client=backend_http_client,
            )
            self._publisher = BackendTelemetryPublisher(self._http_client)
            self._publisher.attach_decision_engine(
                self.decision_engine,
                driver_id=self.driver_id,
                device_id=self.device_id,
            )

        self.server = LocalCameraBridgeServer(
            self.bridge_cfg,
            self.frame_queue,
            pairing=self.pairing,
            status_provider=self.build_derived_status,
        )

    def build_derived_status(self) -> Dict[str, Any]:
        """Return compact derived Module 6/7 telemetry (NEVER raw camera frames)."""
        cam_status = self.camera_worker.get_status()
        ecg_status = self.pipeline.ecg_worker.get_status()
        snap = self.pipeline.build_status_snapshot()
        decision = self.decision_engine.get_latest_event()

        # Never leak stale biometrics or falsely claim WARMING_UP if camera timed out/disconnected
        vision_pipe_status = snap.status.value
        latest_obs: Optional[VisionObservation] = None
        face_present_pct: Optional[float] = None

        if cam_status.connected and cam_status.last_monotonic_sec is not None:
            recent_obs = self.camera_worker.buffer.get_window(
                max(0.0, cam_status.last_monotonic_sec - 5.0),
                cam_status.last_monotonic_sec + 1.0,
            )
            if recent_obs:
                latest_obs = recent_obs[-1]
                detected_count = sum(1 for item in recent_obs if item.face_detected)
                face_present_pct = round(100.0 * detected_count / len(recent_obs), 1)
        elif cam_status.last_error:
            vision_pipe_status = "SENSOR_UNAVAILABLE"

        multimodal_active = bool(cam_status.connected and ecg_status.connected)

        return {
            "driver_id": self.driver_id,
            "device_id": self.device_id,
            "session_id": self.session_id or self.decision_engine.session_id,
            "vision_pipeline_status": vision_pipe_status,
            "camera_worker_connected": cam_status.connected,
            "camera_health": cam_status.health.value,
            "camera_frames_processed": cam_status.sample_or_frame_count,
            "camera_measured_fps": round(cam_status.measured_rate_hz, 2),
            "warmup_remaining_sec": snap.quality.get("warmup_remaining_sec"),
            "face_detected": (
                latest_obs.face_detected if latest_obs is not None else None
            ),
            "face_present_pct": face_present_pct,
            "ecg_connected": ecg_status.connected,
            "ecg_health": ecg_status.health.value,
            "multimodal_active": multimodal_active,
            "decision_state": (
                decision.decision_state.value if decision is not None else None
            ),
            "alert_level": (
                decision.alert_level.value if decision is not None else None
            ),
            "derived_metrics": (
                {
                    "ear": (
                        round(latest_obs.avg_ear, 4)
                        if latest_obs.avg_ear is not None
                        else None
                    ),
                    "mar": (
                        round(latest_obs.mar, 4)
                        if latest_obs.mar is not None
                        else None
                    ),
                    "perclos_pct": round(latest_obs.rolling_perclos_pct, 2),
                    "blink_rate_bpm": round(
                        latest_obs.rolling_blink_rate_bpm, 2
                    ),
                    "pose_valid": latest_obs.pose_valid,
                }
                if latest_obs is not None
                else None
            ),
        }

    def start(self) -> str:
        """Start bridge WebSocket server, Module 6 pipeline, and optional Module 9 publisher."""
        self.source_adapter.reset_for_restart()
        if self._publisher is not None:
            self._publisher.start()
        self.pipeline.start(start_coordinator_thread=True)
        self.server.start()
        return self.pairing.current_token()

    def stop(self) -> None:
        """Gracefully shut down server, source adapter, Module 6 pipeline, and publisher."""
        self.server.stop()
        self.source_adapter.close()
        self.pipeline.stop()
        if self._publisher is not None:
            self._publisher.stop()
        if self._http_client is not None:
            self._http_client.close()
