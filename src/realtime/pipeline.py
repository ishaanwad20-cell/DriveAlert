"""End-to-end real-time multimodal orchestration backend (camera + ECG -> Module 5.4)."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import threading
import time
from typing import Callable, Dict, List, Optional, Union

from src.ecg.config import load_ecg_config
from src.inference import DriveAlertPredictor
from src.ml.config import load_ml_config
from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.camera_worker import CameraWorker
from src.realtime.config import RealtimeConfig, load_realtime_config
from src.realtime.ecg_worker import ECGWorker
from src.realtime.feature_adapter import FeatureAdapter
from src.realtime.inference_engine import RealtimeInferenceEngine
from src.realtime.synchronizer import MultimodalSynchronizer
from src.realtime.types import (
    PipelineStatus,
    RealtimePredictionOutput,
    StreamStatus,
)
from src.realtime.window_builder import WindowBuilder
from src.vision.config import load_vision_config

logger = logging.getLogger(__name__)

PredictionCallback = Callable[[RealtimePredictionOutput], None]


class RealtimePipeline:
    """Thread-safe coordinator uniting camera, ECG, rolling windows, and Module 5.4 inference."""

    def __init__(
        self,
        rt_cfg: Optional[RealtimeConfig] = None,
        *,
        camera_worker: Optional[CameraWorker] = None,
        ecg_worker: Optional[ECGWorker] = None,
        predictor: Optional[DriveAlertPredictor] = None,
        on_prediction: Optional[PredictionCallback] = None,
        start_monotonic_sec: Optional[float] = None,
    ) -> None:
        self.rt_cfg = rt_cfg or load_realtime_config("configs/realtime.yaml")
        self.vision_cfg = load_vision_config(self.rt_cfg.references.vision_config)
        self.ecg_cfg = load_ecg_config(self.rt_cfg.references.ecg_config)
        self.ml_cfg = load_ml_config(self.rt_cfg.references.ml_config)

        self.vision_buffer = (
            camera_worker.buffer
            if camera_worker is not None and getattr(camera_worker, "buffer", None) is not None
            else VisionRollingBuffer(
                retention_sec=self.rt_cfg.windowing.vision_buffer_sec,
                max_entries=self.rt_cfg.windowing.vision_max_entries,
            )
        )
        self.ecg_buffer = (
            ecg_worker.buffer
            if ecg_worker is not None and getattr(ecg_worker, "buffer", None) is not None
            else ECGRollingBuffer(
                retention_sec=self.rt_cfg.windowing.ecg_buffer_sec,
                max_samples=self.rt_cfg.windowing.ecg_max_samples,
            )
        )

        self.camera_worker = camera_worker or CameraWorker(
            self.rt_cfg.camera,
            vision_cfg=self.vision_cfg,
            buffer=self.vision_buffer,
            replay_cfg=self.rt_cfg.replay,
        )
        self.ecg_worker = ecg_worker or ECGWorker(
            self.rt_cfg.ecg,
            buffer=self.ecg_buffer,
            replay_cfg=self.rt_cfg.replay,
            channel_aliases=self.ecg_cfg.dataset.channel_aliases,
        )

        self.window_builder = WindowBuilder(
            self.rt_cfg,
            ecg_cfg=self.ecg_cfg,
        )
        self.synchronizer = MultimodalSynchronizer(
            self.rt_cfg,
            self.window_builder,
            start_monotonic_sec=start_monotonic_sec,
        )
        self.feature_adapter = FeatureAdapter(ml_cfg=self.ml_cfg)
        self.inference_engine = RealtimeInferenceEngine(
            self.rt_cfg.inference,
            predictor=predictor,
            feature_adapter=self.feature_adapter,
        )

        self._callbacks: List[PredictionCallback] = []
        if on_prediction is not None:
            self._callbacks.append(on_prediction)

        self._state_lock = threading.RLock()
        self._stop_event = threading.Event()
        self._coord_thread: Optional[threading.Thread] = None
        self._latest_output: Optional[RealtimePredictionOutput] = None
        self._history: List[RealtimePredictionOutput] = []

        self._jsonl_path: Optional[Path] = (
            Path(self.rt_cfg.logging.output_jsonl_path)
            if self.rt_cfg.logging.output_jsonl_path
            else None
        )
        if self._jsonl_path is not None:
            self._jsonl_path.parent.mkdir(parents=True, exist_ok=True)

    def register_callback(self, callback: PredictionCallback) -> None:
        """Register a downstream consumer callback (e.g., Module 7 decision/alert layer)."""
        with self._state_lock:
            self._callbacks.append(callback)

    def _emit_to_jsonl(self, output: RealtimePredictionOutput) -> None:
        if self._jsonl_path is None:
            return
        with self._jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(output.to_dict()) + "\n")

    def build_status_snapshot(
        self, *, now_monotonic_sec: Optional[float] = None
    ) -> RealtimePredictionOutput:
        """Return live pipeline state during WARMING_UP / PROCESSING before next step boundary."""
        now = time.monotonic() if now_monotonic_sec is None else float(now_monotonic_sec)
        cam_status = self.camera_worker.get_status()
        ecg_status = self.ecg_worker.get_status()
        v_stats = self.vision_buffer.snapshot_stats()
        e_stats = self.ecg_buffer.snapshot_stats()
        rem = self.synchronizer.warmup_remaining_sec(
            self.vision_buffer, self.ecg_buffer, now
        )

        with self._state_lock:
            last_out = self._latest_output

        if rem > 0.0:
            state = PipelineStatus.WARMING_UP
        elif last_out is not None:
            return last_out
        else:
            state = PipelineStatus.PROCESSING

        return RealtimePredictionOutput(
            timestamp=datetime.now(timezone.utc).isoformat(),
            monotonic_sec=now,
            window_id="warmup" if rem > 0.0 else "pending",
            window_index=0,
            window_duration_sec=float(self.rt_cfg.windowing.window_duration_sec),
            status=state,
            model_id=self.inference_engine.model_id,
            model_version=self.inference_engine.artifact.model_version,
            prediction={
                "task": self.inference_engine.artifact.task,
                "class": None,
                "label": None,
                "probabilities": None,
                "positive_probability": None,
                "decision_margin": None,
            },
            modalities={
                "vision_available": cam_status.connected,
                "ecg_available": ecg_status.connected,
                "model_modality": self.inference_engine.artifact.modality,
                "is_late_fusion": self.inference_engine.artifact.is_late_fusion,
            },
            quality={
                "camera_status": cam_status.health.value,
                "ecg_status": ecg_status.health.value,
                "vision_buffer_count": int(v_stats["count"] or 0),
                "ecg_buffer_samples": int(e_stats["count"] or 0),
                "warmup_remaining_sec": round(rem, 2),
                "camera_fps": round(cam_status.measured_rate_hz, 2),
                "ecg_measured_fs_hz": round(ecg_status.measured_rate_hz, 2),
            },
            features={},
            processing={
                "window_ready": False,
                "inference_latency_ms": 0.0,
                "warmup_remaining_sec": round(rem, 2),
            },
            reasons=["warming_up_60s_window"] if rem > 0.0 else ["awaiting_step_window"],
        )

    def step_once(
        self, *, now_monotonic_sec: Optional[float] = None
    ) -> Optional[RealtimePredictionOutput]:
        """Poll synchronizer once; if a 10s step window is due, compute & publish prediction."""
        now = time.monotonic() if now_monotonic_sec is None else float(now_monotonic_sec)
        cam_status: StreamStatus = self.camera_worker.get_status()
        ecg_status: StreamStatus = self.ecg_worker.get_status()

        window = self.synchronizer.poll_window(
            self.vision_buffer,
            self.ecg_buffer,
            cam_status,
            ecg_status,
            now_monotonic_sec=now,
        )
        if window is None:
            return None

        output = self.inference_engine.predict_window(window, now_monotonic_sec=now)
        with self._state_lock:
            self._latest_output = output
            self._history.append(output)
            callbacks = list(self._callbacks)

        self._emit_to_jsonl(output)
        for cb in callbacks:
            try:
                cb(output)
            except Exception as exc:
                logger.warning("Downstream prediction callback raised exception: %s", exc)
        return output

    def _coordinator_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                out = self.step_once()
                if out is not None:
                    # Drain any backlogged replay windows smoothly if fast replay jumped ahead
                    continue
            except Exception as exc:
                logger.exception("Realtime coordinator step failed: %s", exc)
            self._stop_event.wait(0.1)

    def start(self, *, start_coordinator_thread: bool = True) -> None:
        """Start camera worker, ECG worker, and optional background coordinator loop."""
        self._stop_event.clear()
        self.camera_worker.start()
        self.ecg_worker.start()
        if start_coordinator_thread and (
            self._coord_thread is None or not self._coord_thread.is_alive()
        ):
            self._coord_thread = threading.Thread(
                target=self._coordinator_loop,
                name="DriveAlert-RealtimeCoordinator",
                daemon=True,
            )
            self._coord_thread.start()

    def stop(self, timeout_sec: float = 3.0) -> None:
        """Gracefully shut down coordinator, camera worker, and ECG worker."""
        self._stop_event.set()
        if self._coord_thread is not None and self._coord_thread.is_alive():
            self._coord_thread.join(timeout=timeout_sec)
        self.camera_worker.stop(timeout_sec=timeout_sec)
        self.ecg_worker.stop(timeout_sec=timeout_sec)

    def get_latest_output(self) -> Optional[RealtimePredictionOutput]:
        """Return latest completed window output (or None if still in initial warm-up)."""
        with self._state_lock:
            return self._latest_output

    def get_history(self) -> List[RealtimePredictionOutput]:
        """Return shallow copy of emitted window predictions."""
        with self._state_lock:
            return list(self._history)
