"""Unit and integration tests for Module 6 real-time multimodal integration."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import threading
import time
import unittest

import numpy as np
import pandas as pd

from src.ecg.hrv import compute_hrv_metrics
from src.ecg.loader import ECGRecording
from src.ecg.preprocessing import preprocess_ecg
from src.ecg.r_peak_detector import detect_r_peaks
from src.realtime.buffers import ECGRollingBuffer, VisionRollingBuffer
from src.realtime.camera_worker import CameraWorker, VideoReplaySource
from src.realtime.config import (
    CameraRealtimeConfig,
    ECGRealtimeConfig,
    ReplayRealtimeConfig,
    SerialECGAdapterConfig,
    load_realtime_config,
)
from src.realtime.ecg_worker import (
    ECGAcquisitionError,
    ECGWorker,
    ReplayECGAdapter,
    SerialECGAdapter,
)
from src.realtime.monitor import RealtimeMonitor
from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import (
    ECGSampleBlock,
    PipelineStatus,
    SensorHealthStatus,
    VisionObservation,
)
from src.vision.config import load_vision_config


def _synthetic_ecg_waveform(duration_sec: float = 75.0, fs_hz: float = 256.0, bpm: float = 72.0) -> np.ndarray:
    """Deterministic Gaussian-QRS synthetic ECG test fixture (NOT real physiological data)."""
    n = int(round(duration_sec * fs_hz))
    t = np.arange(n, dtype=np.float64) / fs_hz
    rr_sec = 60.0 / bpm
    sig = 0.02 * np.sin(2.0 * np.pi * 0.25 * t)  # gentle respiratory baseline drift
    beat_t = 0.5
    while beat_t < duration_sec:
        dt = t - beat_t
        sig += 1.2 * np.exp(-0.5 * (dt / 0.012) ** 2)
        sig -= 0.25 * np.exp(-0.5 * ((dt + 0.025) / 0.008) ** 2)
        sig += 0.30 * np.exp(-0.5 * ((dt - 0.22) / 0.045) ** 2)
        beat_t += rr_sec
    return sig


def _push_synthetic_vision_stream(
    buf: VisionRollingBuffer,
    t0: float,
    duration_sec: float,
    *,
    fps: float = 10.0,
    face_present: bool = True,
    blink_every_n: int = 25,
) -> int:
    n_frames = int(round(duration_sec * fps))
    for i in range(n_frames):
        t = t0 + i / fps
        is_blink = face_present and (blink_every_n > 0) and (i % blink_every_n == blink_every_n - 1)
        ear_val = (0.18 if is_blink else 0.30) if face_present else None
        obs = VisionObservation(
            monotonic_sec=t,
            wall_time_iso=datetime.now(timezone.utc).isoformat(),
            frame_index=i + 1,
            fps=fps,
            face_detected=face_present,
            avg_ear=ear_val,
            mar=0.35 if face_present else None,
            blink_detected_this_frame=is_blink,
            prolonged_closure=False,
            yawn_detected_this_frame=False,
            pose_valid=face_present,
            pose_pitch=1.5 if face_present else None,
            pose_yaw=-2.0 if face_present else None,
            pose_roll=0.5 if face_present else None,
        )
        buf.append(obs)
    return n_frames


class _BrokenFrameSource:
    def open(self) -> None:
        raise RuntimeError("Simulated disconnected camera")

    def read(self):
        raise RuntimeError("No frames")

    def release(self) -> None:
        pass


class _FailingPredictor:
    def __init__(self, real_predictor) -> None:
        self._real = real_predictor

    def get_model(self, model_id: str):
        return self._real.get_model(model_id)

    def predict_model(self, *args, **kwargs):
        raise RuntimeError("Injected inference engine error")


class TestBuffersAndSynchronization(unittest.TestCase):
    """Tests for thread-safe monotonic rolling buffers and 60s/10s synchronization."""

    def test_vision_buffer_deduplicates_orders_and_bounds_memory(self) -> None:
        buf = VisionRollingBuffer(retention_sec=10.0, max_entries=5)
        for idx, t in enumerate([10.0, 12.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0]):
            buf.append(
                VisionObservation(
                    monotonic_sec=t,
                    wall_time_iso="2026-12-04T00:00:00Z",
                    frame_index=idx,
                    fps=30.0,
                    face_detected=True,
                    avg_ear=0.3,
                    mar=0.3,
                    blink_detected_this_frame=False,
                    prolonged_closure=False,
                    yawn_detected_this_frame=False,
                    pose_valid=True,
                    pose_pitch=0.0,
                    pose_yaw=0.0,
                    pose_roll=0.0,
                )
            )
        self.assertGreaterEqual(buf.duplicate_count, 1)
        self.assertGreaterEqual(buf.out_of_order_count, 1)
        stats = buf.snapshot_stats()
        self.assertLessEqual(int(stats["count"]), 5)
        win = buf.get_window(12.0, 16.0)
        self.assertEqual([round(o.monotonic_sec, 1) for o in win], [12.0, 13.0, 14.0, 15.0, 16.0])

    def test_ecg_buffer_drops_stale_and_deduplicates(self) -> None:
        buf = ECGRollingBuffer(retention_sec=5.0, max_samples=500)
        buf.append_block(np.linspace(100.0, 104.0, 100), np.ones(100))
        # Stale timestamps (< latest - retention)
        accepted_stale = buf.append_block(np.array([90.0, 91.0]), np.array([1.0, 1.0]))
        self.assertEqual(accepted_stale, 0)
        self.assertEqual(buf.dropped_stale_count, 2)
        # Duplicate timestamp block
        accepted_dup = buf.append_block(np.array([104.0]), np.array([1.0]))
        self.assertEqual(accepted_dup, 0)
        self.assertGreaterEqual(buf.duplicate_count, 1)

    def test_warmup_60s_and_step_10s_schedule(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.camera.enabled = True
        cfg.ecg.enabled = True
        cfg.replay.playback_speed = 0.0
        t0 = 500.0
        pipe = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)
        # Push initial 25s first and verify 60s warm-up gate is respected
        _push_synthetic_vision_stream(pipe.vision_buffer, t0, 25.0, fps=10.0)
        sig_full = _synthetic_ecg_waveform(82.0, fs_hz=256.0, bpm=70.0)
        n25 = 25 * 256
        pipe.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(n25) / 256.0,
                values=sig_full[:n25],
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="synthetic_fixture",
            )
        )
        # Force camera status connected
        with pipe.camera_worker._status_lock:
            pipe.camera_worker._status.connected = True
            pipe.camera_worker._status.health = SensorHealthStatus.GOOD

        # Before 60s warm-up elapses: WARMING_UP and step_once emits None
        warm_snap = pipe.build_status_snapshot(now_monotonic_sec=t0 + 25.0)
        self.assertEqual(warm_snap.status, PipelineStatus.WARMING_UP)
        self.assertGreater(pipe.synchronizer.warmup_remaining_sec(pipe.vision_buffer, pipe.ecg_buffer, t0 + 25.0), 34.0)
        self.assertIsNone(pipe.step_once(now_monotonic_sec=t0 + 59.0))

        # Stream remainder up to 82s
        _push_synthetic_vision_stream(pipe.vision_buffer, t0 + 25.0, 57.0, fps=10.0)
        pipe.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(n25, sig_full.size) / 256.0,
                values=sig_full[n25:],
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="synthetic_fixture",
            )
        )

        # At >= 80s: emits exactly [500..560], [510..570], [520..580] every 10s
        cfg.replay.playback_speed = 1.0
        emitted = []
        for check_t in (t0 + 60.0, t0 + 70.0, t0 + 80.0, t0 + 80.5):
            out = pipe.step_once(now_monotonic_sec=check_t)
            if out is not None:
                emitted.append(out)
        self.assertEqual(len(emitted), 3)
        self.assertEqual([o.window_id for o in emitted], ["win-00001", "win-00002", "win-00003"])
        self.assertTrue(all(o.status == PipelineStatus.PREDICTION_READY for o in emitted))
        pipe.stop()


class TestRealtimeAdaptersAndModelCompatibility(unittest.TestCase):
    """Tests for CSV/EDF ECG replay, missing serial error, schema parity, and M5.4 models."""

    def test_serial_adapter_requires_port_and_handles_missing_hardware_clearly(self) -> None:
        adp = SerialECGAdapter(SerialECGAdapterConfig(port=None))
        with self.assertRaises(ECGAcquisitionError):
            adp.open()

        adp_port = SerialECGAdapter(SerialECGAdapterConfig(port="/dev/cu.nonexistent_port_xyz"))
        with self.assertRaises(ECGAcquisitionError):
            adp_port.open()

    def test_csv_ecg_replay_and_all_exported_m54_models(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.camera.enabled = True
        cfg.ecg.enabled = True
        cfg.replay.playback_speed = 0.0

        sig = _synthetic_ecg_waveform(65.0, fs_hz=256.0, bpm=72.0)
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "ecg_sample.csv"
            pd.DataFrame({"time_sec": np.arange(sig.size) / 256.0, "ecg": sig}).to_csv(csv_path, index=False)

            rep_cfg = ReplayRealtimeConfig(
                ecg_path=str(csv_path),
                ecg_csv_value_column="ecg",
                ecg_csv_time_column="time_sec",
                playback_speed=0.0,
            )
            t0 = 200.0
            adp = ReplayECGAdapter(replay_cfg=rep_cfg, chunk_size_samples=1024, base_monotonic_sec=t0)
            adp.open()

            pipe = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)
            while True:
                try:
                    pipe.ecg_worker.push_block(adp.read_block())
                except EOFError:
                    break
            adp.close()

            _push_synthetic_vision_stream(pipe.vision_buffer, t0, 62.0, fps=10.0)
            with pipe.camera_worker._status_lock:
                pipe.camera_worker._status.connected = True
                pipe.camera_worker._status.health = SensorHealthStatus.GOOD

            # Compare ECG HRV directly with Module 3 reference
            filt = preprocess_ecg(sig[: 60 * 256 + 1], 256.0, pipe.ecg_cfg.preprocessing)
            ref_peaks = detect_r_peaks(filt, 256.0, pipe.ecg_cfg.r_peak)
            ref_hrv = compute_hrv_metrics(
                ref_peaks.rr_intervals_ms,
                config=pipe.ecg_cfg.hrv,
                min_rr_ms=pipe.ecg_cfg.r_peak.min_rr_ms,
                max_rr_ms=pipe.ecg_cfg.r_peak.max_rr_ms,
            )

            # Test both calibrated KSS and margin RBF SVC + PVT late fusion
            for model_id in (
                "kss_multimodal_calibrated",
                "kss_multimodal_rbf_svc",
                "kss_multimodal_rf",
                "pvt_vision_logreg",
                "pvt_late_fusion_logreg",
            ):
                pipe.inference_engine.set_model(model_id)
                win = pipe.window_builder.build_window(
                    window_index=1,
                    start_sec=t0,
                    end_sec=t0 + 60.0,
                    vision_buffer=pipe.vision_buffer,
                    ecg_buffer=pipe.ecg_buffer,
                    cam_status=pipe.camera_worker.get_status(),
                    ecg_status=pipe.ecg_worker.get_status(),
                )
                out = pipe.inference_engine.predict_window(win, now_monotonic_sec=t0 + 60.0)
                self.assertEqual(out.status, PipelineStatus.PREDICTION_READY, msg=model_id)
                self.assertIsNotNone(out.prediction["class"])
                self.assertEqual(len(out.features), pipe.inference_engine.artifact.metadata["n_features"])
                if model_id == "kss_multimodal_rbf_svc":
                    self.assertIsNone(out.prediction["probabilities"])
                    self.assertIsNotNone(out.prediction["decision_margin"])
                else:
                    self.assertIsNotNone(out.prediction["probabilities"])
                    self.assertAlmostEqual(out.features["hr_mean_bpm"], ref_hrv.mean_hr_bpm, delta=0.5) if "hr_mean_bpm" in out.features else None
            pipe.stop()


class TestFailureModesIsolationAndDashboard(unittest.TestCase):
    """Tests for missing/invalid/stale data, sensor isolation, inference failure, and shutdown."""

    def test_missing_camera_does_not_crash_ecg_and_reports_sensor_unavailable(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.camera.enabled = True
        cfg.camera.reconnect_interval_sec = 0.05
        cfg.ecg.enabled = True
        cfg.inference.model_id = "kss_multimodal_calibrated"

        t0 = 100.0
        cam_worker = CameraWorker(cfg.camera, frame_source=_BrokenFrameSource())
        pipe = RealtimePipeline(rt_cfg=cfg, camera_worker=cam_worker, start_monotonic_sec=t0)
        sig = _synthetic_ecg_waveform(65.0, fs_hz=256.0, bpm=68.0)
        pipe.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(sig.size) / 256.0,
                values=sig,
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="synthetic_fixture",
            )
        )
        cam_worker.start()
        time.sleep(0.15)
        self.assertEqual(cam_worker.get_status().health, SensorHealthStatus.UNAVAILABLE)
        self.assertEqual(pipe.ecg_worker.get_status().health, SensorHealthStatus.GOOD)

        out = pipe.step_once(now_monotonic_sec=t0 + 60.0)
        self.assertIsNotNone(out)
        self.assertEqual(out.status, PipelineStatus.SENSOR_UNAVAILABLE)
        self.assertFalse(out.modalities["vision_available"])
        self.assertEqual(out.features, {})
        pipe.stop()

    def test_missing_modality_fallback_on_pvt_late_fusion(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.inference.model_id = "pvt_late_fusion_logreg"
        cfg.inference.allow_missing_modality_fallback = True
        t0 = 300.0
        pipe = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)
        _push_synthetic_vision_stream(pipe.vision_buffer, t0, 62.0, fps=10.0)
        with pipe.camera_worker._status_lock:
            pipe.camera_worker._status.connected = True
            pipe.camera_worker._status.health = SensorHealthStatus.GOOD

        out = pipe.step_once(now_monotonic_sec=t0 + 60.0)
        self.assertIsNotNone(out)
        self.assertEqual(out.status, PipelineStatus.PREDICTION_READY)
        self.assertTrue(out.modalities["vision_available"])
        self.assertFalse(out.modalities["ecg_available"])
        self.assertEqual(len(out.features), 19)
        pipe.stop()

    def test_flatline_ecg_insufficient_face_stale_data_and_inference_error(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        t0 = 400.0
        pipe = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)
        _push_synthetic_vision_stream(pipe.vision_buffer, t0, 62.0, fps=10.0, face_present=False)
        flat_ecg = np.zeros(62 * 256, dtype=np.float64)
        pipe.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(flat_ecg.size) / 256.0,
                values=flat_ecg,
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="flatline_fixture",
            )
        )
        with pipe.camera_worker._status_lock:
            pipe.camera_worker._status.connected = True

        out_insuff = pipe.step_once(now_monotonic_sec=t0 + 60.0)
        self.assertIsNotNone(out_insuff)
        self.assertEqual(out_insuff.status, PipelineStatus.INSUFFICIENT_DATA)
        self.assertTrue(out_insuff.quality["ecg_flatline"])
        self.assertEqual(out_insuff.quality["face_detection_pct"], 0.0)

        # Stale data check: push only up to t0 + 40, evaluate window ending at t0 + 60
        pipe2 = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)
        _push_synthetic_vision_stream(pipe2.vision_buffer, t0, 40.0, fps=10.0, face_present=True)
        sig_short = _synthetic_ecg_waveform(40.0, fs_hz=256.0)
        pipe2.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(sig_short.size) / 256.0,
                values=sig_short,
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="stale_fixture",
            )
        )
        with pipe2.camera_worker._status_lock:
            pipe2.camera_worker._status.connected = True
        out_stale = pipe2.step_once(now_monotonic_sec=t0 + 60.0)
        self.assertIsNotNone(out_stale)
        self.assertEqual(out_stale.status, PipelineStatus.INSUFFICIENT_DATA)
        self.assertEqual(out_stale.quality["camera_status"], "STALE")

        # Inference failure isolation check -> INFERENCE_ERROR without exception propagation
        cfg_err = load_realtime_config("configs/realtime.yaml")
        failing_pred = _FailingPredictor(pipe.inference_engine.predictor)
        pipe3 = RealtimePipeline(rt_cfg=cfg_err, predictor=failing_pred, start_monotonic_sec=t0)
        _push_synthetic_vision_stream(pipe3.vision_buffer, t0, 62.0, fps=10.0, face_present=True)
        sig_ok = _synthetic_ecg_waveform(62.0, fs_hz=256.0)
        pipe3.ecg_worker.push_block(
            ECGSampleBlock(
                timestamps_monotonic_sec=t0 + np.arange(sig_ok.size) / 256.0,
                values=sig_ok,
                wall_time_iso="2026-12-04T00:00:00Z",
                sampling_rate_hz_nominal=256.0,
                source_name="ok_fixture",
            )
        )
        with pipe3.camera_worker._status_lock:
            pipe3.camera_worker._status.connected = True
        out_err = pipe3.step_once(now_monotonic_sec=t0 + 60.0)
        self.assertIsNotNone(out_err)
        self.assertEqual(out_err.status, PipelineStatus.INFERENCE_ERROR)
        pipe.stop()
        pipe2.stop()
        pipe3.stop()

    def test_monitor_renders_dashboard_and_pipeline_shuts_down_cleanly(self) -> None:
        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.camera.enabled = False
        cfg.ecg.enabled = True
        cfg.replay.playback_speed = 0.0

        sig = _synthetic_ecg_waveform(5.0, fs_hz=256.0)
        adp = ReplayECGAdapter(
            recording=ECGRecording(
                signal=sig,
                sampling_rate_hz=256.0,
                timestamps_sec=np.arange(sig.size, dtype=np.float64) / 256.0,
                channel_name="ECG",
                source_path="mem.csv",
            ),
            replay_cfg=ReplayRealtimeConfig(playback_speed=0.0, loop=True),
            chunk_size_samples=64,
        )
        seen = []
        ecg_worker = ECGWorker(cfg.ecg, adapter=adp)
        pipe = RealtimePipeline(rt_cfg=cfg, ecg_worker=ecg_worker, on_prediction=seen.append)
        monitor = RealtimeMonitor(pipe)

        base_threads = threading.active_count()
        pipe.start(start_coordinator_thread=True)
        time.sleep(0.15)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        canvas = monitor.render_dashboard_frame(frame)
        self.assertEqual(canvas.shape, (540, 1220, 3))
        pipe.stop(timeout_sec=2.0)
        time.sleep(0.05)
        self.assertLessEqual(threading.active_count(), base_threads)


class TestDROZYVideoAndECGReplayIntegration(unittest.TestCase):
    """Real DROZY video + EDF replay parity integration test (skips if external data absent)."""

    def test_drozy_trial_4_or_1_60s_replay_matches_module4_hrv(self) -> None:
        vid_path = Path("data/external/drozy/raw/videos_i8/1-1.mp4")
        edf_path = Path("data/external/drozy/raw/psg/1-1.edf")
        ref_csv = Path("data/features/drozy_windows_60s_10s.csv")
        if not (vid_path.exists() and edf_path.exists() and ref_csv.exists()):
            self.skipTest("DROZY raw dataset not present for integration replay test.")

        cfg = load_realtime_config("configs/realtime.yaml")
        cfg.camera.source_mode = "video_replay"
        cfg.ecg.source_mode = "replay"
        cfg.replay.video_path = str(vid_path)
        cfg.replay.ecg_path = str(edf_path)
        cfg.replay.playback_speed = 0.0

        t0 = 1000.0
        pipe = RealtimePipeline(rt_cfg=cfg, start_monotonic_sec=t0)

        ecg_adp = ReplayECGAdapter(
            replay_cfg=cfg.replay, chunk_size_samples=512, base_monotonic_sec=t0
        )
        ecg_adp.open()
        for _ in range(61):
            pipe.ecg_worker.push_block(ecg_adp.read_block())
        ecg_adp.close()

        # Feed real frames with synthetic stride=10 frames (~6s equivalent? No, process 61s @ ~3 FPS = 183 frames
        # Wait: process 61s @ 6th frame or 10Hz subset from real video for fast <3s CI integration test!)
        vid_src = VideoReplaySource(str(vid_path), playback_speed=0.0)
        vid_src.open()
        step_frames = 3  # sample 10 FPS from 30 FPS real video -> 610 frames (~3s runtime)
        frame_idx = 0
        while True:
            t_frame = frame_idx / 30.0
            if t_frame > 61.0:
                break
            try:
                frame, fps = vid_src.read()
            except EOFError:
                break
            if frame_idx % step_frames == 0:
                pipe.camera_worker.process_single_frame(
                    frame, fps=fps / step_frames, timestamp_monotonic_sec=t0 + t_frame
                )
            frame_idx += 1
        vid_src.release()

        out = pipe.step_once(now_monotonic_sec=t0 + 61.0)
        self.assertIsNotNone(out)
        self.assertEqual(out.status, PipelineStatus.PREDICTION_READY)

        ref_df = pd.read_csv(ref_csv)
        ref_row = ref_df[(ref_df["trial_id"] == "1-1") & (ref_df["window_idx"] == 0)].iloc[0]
        self.assertAlmostEqual(out.features["hr_mean_bpm"], float(ref_row["hr_mean_bpm"]), places=3)
        self.assertAlmostEqual(out.features["sdnn_ms"], float(ref_row["sdnn_ms"]), places=3)
        self.assertAlmostEqual(out.features["rmssd_ms"], float(ref_row["rmssd_ms"]), places=3)
        self.assertEqual(int(out.quality["valid_rr_count"]), int(ref_row["valid_rr_count"]))
        pipe.stop()
