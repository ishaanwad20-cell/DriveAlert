"""Lightweight local OpenCV monitoring dashboard & headless loop for Module 6."""

import queue
import time
from typing import List, Optional, Tuple

import cv2
import numpy as np

from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import PipelineStatus, RealtimePredictionOutput, VisionObservation
from src.vision.visualizer import VisionVisualizer


def _draw_sparkline(
    canvas: np.ndarray,
    values: np.ndarray,
    *,
    origin: Tuple[int, int],
    size: Tuple[int, int],
    color: Tuple[int, int, int],
    label: str,
    y_bounds: Optional[Tuple[float, float]] = None,
) -> None:
    """Render a clean real-time signal trace (EAR trend or ECG waveform) onto BGR canvas."""
    x0, y0 = origin
    w, h = size
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), (35, 35, 35), -1)
    cv2.rectangle(canvas, (x0, y0), (x0 + w, y0 + h), (80, 80, 80), 1)
    cv2.putText(canvas, label, (x0 + 8, y0 + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (210, 210, 210), 1, cv2.LINE_AA)

    finite = values[np.isfinite(values)]
    if finite.size < 2:
        cv2.putText(canvas, "No finite signal", (x0 + 12, y0 + h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (140, 140, 140), 1, cv2.LINE_AA)
        return

    if y_bounds is not None:
        ymin, ymax = y_bounds
    else:
        ymin = float(np.min(finite))
        ymax = float(np.max(finite))
        if abs(ymax - ymin) < 1e-6:
            ymin -= 1.0
            ymax += 1.0

    # Replace non-finite entries cleanly via linear interpolation only for display polyline breaks
    pad_top = 26
    pad_bot = 8
    usable_h = max(10, h - pad_top - pad_bot)
    xs = np.linspace(x0 + 6, x0 + w - 6, values.size)
    pts: List[Tuple[int, int]] = []
    for x, val in zip(xs, values):
        if not np.isfinite(val):
            if len(pts) >= 2:
                cv2.polylines(canvas, [np.array(pts, dtype=np.int32)], False, color, 1, cv2.LINE_AA)
            pts = []
            continue
        norm = (float(val) - ymin) / max(1e-9, (ymax - ymin))
        norm = min(1.0, max(0.0, norm))
        y = int(round(y0 + h - pad_bot - norm * usable_h))
        pts.append((int(round(x)), y))
    if len(pts) >= 2:
        cv2.polylines(canvas, [np.array(pts, dtype=np.int32)], False, color, 1, cv2.LINE_AA)


class RealtimeMonitor:
    """Renders real-time camera, ECG/HRV traces, quality, and Module 5.4 prediction dashboard."""

    def __init__(
        self,
        pipeline: RealtimePipeline,
        decision_engine: Optional[object] = None,
    ) -> None:
        self.pipeline = pipeline
        self.decision_engine = decision_engine
        self.visualizer = VisionVisualizer(pipeline.vision_cfg)

    def render_dashboard_frame(
        self,
        cam_frame: Optional[np.ndarray],
        *,
        latest_obs: Optional[VisionObservation] = None,
        status_snapshot: Optional[RealtimePredictionOutput] = None,
    ) -> np.ndarray:
        """Build composite BGR monitoring frame combining camera view and telemetry sidebar."""
        cam_h, cam_w = 540, 720
        side_w = 500
        canvas = np.zeros((cam_h, cam_w + side_w, 3), dtype=np.uint8)
        canvas[:] = (18, 18, 22)

        if cam_frame is not None and cam_frame.size > 0:
            resized = cv2.resize(cam_frame, (cam_w, cam_h))
            canvas[:, :cam_w] = resized
        else:
            cv2.putText(
                canvas,
                "CAMERA UNAVAILABLE",
                (cam_w // 2 - 140, cam_h // 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.85,
                (60, 75, 240),
                2,
                cv2.LINE_AA,
            )

        snap = status_snapshot or self.pipeline.build_status_snapshot()
        x0 = cam_w + 16
        y = 26

        def _put(text: str, color=(235, 235, 235), scale: float = 0.50, step: int = 22) -> None:
            nonlocal y
            cv2.putText(canvas, text, (x0, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)
            y += step

        _put("DriveAlert Module 6 Monitor", (235, 200, 50), scale=0.62, step=26)
        _put(f"Model: {snap.model_id}", (210, 210, 210), scale=0.45, step=20)
        _put(f"Pipeline Status: {snap.status.value}", (0, 200, 255) if snap.status != PipelineStatus.PREDICTION_READY else (70, 220, 100), scale=0.52, step=22)

        pred = snap.prediction
        if snap.status == PipelineStatus.PREDICTION_READY:
            _put(f"Task: {pred.get('task')} | Class: {pred.get('class')}", (235, 235, 235), step=20)
            _put(f"Label: {pred.get('label')}", (70, 220, 100), scale=0.48, step=20)
            if pred.get("positive_probability") is not None:
                _put(f"Calibrated Prob (P=1): {pred['positive_probability']:.3f}", (235, 200, 50), step=20)
            elif pred.get("decision_margin") is not None:
                _put(f"Decision Margin (uncalibrated): {pred['decision_margin']:+.3f}", (235, 200, 50), step=20)
            _put(f"Latency: {snap.processing.get('inference_latency_ms', 0.0):.2f} ms", (185, 185, 185), step=22)
        else:
            rem = snap.quality.get("warmup_remaining_sec")
            if rem is not None and snap.status == PipelineStatus.WARMING_UP:
                _put(f"Warm-up remaining: {rem:.1f}s / {snap.window_duration_sec:.0f}s", (0, 200, 255), step=22)
            else:
                _put(f"Reason: {', '.join(snap.reasons[:2]) or 'n/a'}", (0, 195, 255), scale=0.43, step=22)

        qual = snap.quality
        _put(
            f"Camera: {qual.get('camera_status')} | Face Cov: {qual.get('face_detection_pct', 'n/a')}%",
            (220, 220, 220),
            scale=0.44,
            step=19,
        )
        _put(
            f"ECG: {qual.get('ecg_status')} | Valid RR: {qual.get('valid_rr_count', 'n/a')}",
            (220, 220, 220),
            scale=0.44,
            step=19,
        )

        feats = snap.features or {}
        if latest_obs is not None:
            ear_txt = f"{latest_obs.avg_ear:.3f}" if latest_obs.avg_ear is not None else "NaN"
            _put(
                f"Live EAR: {ear_txt} | PERCLOS: {latest_obs.rolling_perclos_pct:.1f}% | Blink: {latest_obs.rolling_blink_rate_bpm:.1f}/m",
                (200, 235, 200),
                scale=0.43,
                step=19,
            )
        if feats and "hr_mean_bpm" in feats:
            _put(
                f"Window HR: {feats['hr_mean_bpm']:.1f} bpm | RMSSD: {feats['rmssd_ms']:.1f} ms | SDNN: {feats['sdnn_ms']:.1f} ms",
                (200, 235, 200),
                scale=0.43,
                step=22,
            )
        else:
            y += 6

        dec_summary = None
        if self.decision_engine is not None and hasattr(self.decision_engine, "get_monitor_summary"):
            dec_summary = self.decision_engine.get_monitor_summary()

        if dec_summary is not None:
            lvl = str(dec_summary.get("alert_level", "INFO"))
            lvl_color = (
                (60, 75, 240)
                if lvl == "HIGH_PRIORITY"
                else ((0, 195, 255) if lvl in ("WARNING", "SYSTEM") else (70, 220, 100))
            )
            mods_txt = "+".join(dec_summary.get("contributing_modalities", [])) or "none"
            _put(
                f"Decision: {dec_summary['decision_state']} ({dec_summary['time_in_current_state_sec']:.0f}s)",
                lvl_color,
                scale=0.45,
                step=18,
            )
            _put(
                f"Alert: {lvl} [{dec_summary['acknowledgement_status']}] | Mods: {mods_txt}",
                lvl_color,
                scale=0.42,
                step=17,
            )
            _put(
                f"Last Alert: {str(dec_summary.get('last_alert_explanation', 'n/a'))[:54]}",
                (190, 190, 200),
                scale=0.39,
                step=18,
            )
            spark_y = max(y, 290)
            ear_h, ecg_h, ecg_gap = 96, 102, 106
        else:
            spark_y = max(y, 260)
            ear_h, ecg_h, ecg_gap = 115, 125, 128

        # EAR sparkline from rolling vision observations
        recent_vis = self.pipeline.vision_buffer.get_recent(max_count=180)
        ear_trace = np.array(
            [np.nan if o.avg_ear is None else o.avg_ear for o in recent_vis],
            dtype=np.float64,
        )
        _draw_sparkline(
            canvas,
            ear_trace,
            origin=(x0, spark_y),
            size=(side_w - 32, ear_h),
            color=(235, 200, 50),
            label="EAR Trend (recent frames)",
            y_bounds=(0.05, 0.45),
        )

        # ECG waveform sparkline
        _, ecg_vals = self.pipeline.ecg_buffer.get_recent(
            duration_sec=float(self.pipeline.rt_cfg.display.ecg_trace_seconds)
        )
        if ecg_vals.size > 600:
            step = max(1, ecg_vals.size // 600)
            ecg_vals = ecg_vals[::step]
        _draw_sparkline(
            canvas,
            ecg_vals,
            origin=(x0, spark_y + ecg_gap),
            size=(side_w - 32, ecg_h),
            color=(70, 220, 100),
            label=f"ECG Waveform (last {self.pipeline.rt_cfg.display.ecg_trace_seconds:.0f}s)",
        )
        return canvas

    def run(self, *, display: bool = True, duration_sec: Optional[float] = None) -> List[RealtimePredictionOutput]:
        """Run the threaded real-time pipeline with optional OpenCV GUI or headless mode."""
        t_start = time.monotonic()
        win_name = self.pipeline.rt_cfg.display.window_name
        last_cam_frame: Optional[np.ndarray] = None
        last_obs: Optional[VisionObservation] = None

        self.pipeline.start(start_coordinator_thread=True)
        try:
            while True:
                if duration_sec is not None and (time.monotonic() - t_start) >= duration_sec:
                    break

                # Drain latest preview frame without blocking acquisition
                while not self.pipeline.camera_worker.preview_queue.empty():
                    try:
                        frame, vis_data, obs = self.pipeline.camera_worker.preview_queue.get_nowait()
                        last_cam_frame = self.visualizer.render(frame, vis_data)
                        last_obs = obs
                    except queue.Empty:
                        break

                if display:
                    dash = self.render_dashboard_frame(
                        last_cam_frame,
                        latest_obs=last_obs,
                    )
                    cv2.imshow(win_name, dash)
                    key = cv2.waitKey(self.pipeline.rt_cfg.display.refresh_ms) & 0xFF
                    if key in (ord("q"), ord("Q")):
                        break
                    if cv2.getWindowProperty(win_name, cv2.WND_PROP_VISIBLE) < 1:
                        break
                else:
                    time.sleep(0.1)
        finally:
            self.pipeline.stop()
            if display:
                cv2.destroyAllWindows()

        return self.pipeline.get_history()
