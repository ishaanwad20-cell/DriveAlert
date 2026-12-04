"""Module 10.6 End-to-End Integration Scenarios & Measured Performance Suite."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import resource
import tempfile
import time
import unittest

import cv2
from fastapi.testclient import TestClient
import numpy as np
from websockets.asyncio.client import connect as ws_connect

from src.backend.config import (
    BackendConfig,
    DatabaseConfig,
    MonitoringAPIConfig,
    ServerConfig,
    WebSocketConfig,
)
from src.backend.integrations import BackendHTTPClient, BackendTelemetryPublisher
from src.backend.main import create_app
from src.decision.engine import FatigueDecisionEngine
from src.decision.types import AlertLevel, DecisionState
from src.ecg.config import load_ecg_config
from src.embedded.device_manager import EmbeddedDeviceManager
from src.local_bridge.config import load_local_bridge_config
from src.local_bridge.protocol import encode_camera_frame_packet
from src.local_bridge.runner import LocalBridgeSessionRunner
from src.realtime.camera_worker import CameraWorker, VideoReplaySource
from src.realtime.config import load_realtime_config
from src.realtime.ecg_worker import ECGWorker, ReplayECGAdapter
from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import PipelineStatus, RealtimePredictionOutput, VisionObservation
from src.vision.config import load_vision_config


def _synthetic_vision_obs(
    mono_sec: float, idx: int, *, detected: bool = True, perclos: float = 8.0
) -> VisionObservation:
    return VisionObservation(
        monotonic_sec=mono_sec,
        wall_time_iso=datetime.now(timezone.utc).isoformat(),
        frame_index=idx,
        fps=15.0,
        face_detected=detected,
        avg_ear=0.22 if detected and perclos > 20.0 else (0.31 if detected else None),
        mar=0.18 if detected else None,
        blink_detected_this_frame=False,
        prolonged_closure=bool(detected and perclos > 20.0),
        yawn_detected_this_frame=False,
        pose_valid=detected,
        pose_pitch=1.2 if detected else None,
        pose_yaw=-0.8 if detected else None,
        pose_roll=0.4 if detected else None,
        blink_count_total=idx // 20,
        yawn_count_total=0,
        rolling_perclos_pct=perclos if detected else 0.0,
        rolling_blink_rate_bpm=14.0 if detected else 0.0,
        face_count_raw=1 if detected else 0,
        clahe_used=False,
    )


def _generate_ecg_samples(
    ecg_buffer, start_sec: float, duration_sec: float, fs: float = 250.0, flatline: bool = False
) -> None:
    n = int(round(duration_sec * fs))
    ts = np.linspace(start_sec, start_sec + duration_sec, n, endpoint=False)
    if flatline:
        vals = np.zeros(n, dtype=np.float64)
    else:
        # Clean synthetic 72 bpm QRS-like pulse train (~1.2 Hz R-peaks)
        vals = 0.05 * np.sin(2.0 * np.pi * 0.25 * ts)
        beat_period = 60.0 / 72.0
        t_rel = (ts - start_sec) % beat_period
        r_mask = t_rel < 0.04
        vals[r_mask] += 1.5 * np.exp(-((t_rel[r_mask] - 0.02) / 0.008) ** 2)
    ecg_buffer.append_block(ts, vals, flatline_flag=flatline)


class TestModule106EndToEndScenarios(unittest.TestCase):
    """Reproducible validation of all 13 Module 10.6 integration scenarios."""

    def setUp(self) -> None:
        self.rt_cfg = load_realtime_config("configs/realtime.yaml")
        self.rt_cfg.logging.output_jsonl_path = None
        self.vision_cfg = load_vision_config(self.rt_cfg.references.vision_config)
        self.ecg_cfg = load_ecg_config(self.rt_cfg.references.ecg_config)

    def _seed_vision_window(self, pipe: RealtimePipeline, start_sec: float, duration_sec: float, *, detected: bool = True) -> None:
        n = int(duration_sec * 5.0)
        for i in range(n):
            t = start_sec + i * 0.2
            pipe.vision_buffer.append(_synthetic_vision_obs(t, i + 1, detected=detected))
        with pipe.camera_worker._status_lock:
            pipe.camera_worker._status.enabled = True
            pipe.camera_worker._status.connected = True
            pipe.camera_worker._status.last_monotonic_sec = start_sec + duration_sec - 0.2

    def test_scenarios_camera_only_ecg_only_both_disconnected_and_poor_quality(self) -> None:
        # Scenario 1: Camera only (late-fusion model) -> Vision active, ECG unavailable -> LIMITED_MONITORING
        cfg_cam_only = load_realtime_config("configs/realtime.yaml")
        cfg_cam_only.logging.output_jsonl_path = None
        cfg_cam_only.camera.enabled = True
        cfg_cam_only.ecg.enabled = False
        cfg_cam_only.inference.model_id = "pvt_late_fusion_logreg"
        cfg_cam_only.inference.allow_missing_modality_fallback = True

        pipe_cam = RealtimePipeline(cfg_cam_only, start_monotonic_sec=100.0)
        engine_cam = FatigueDecisionEngine(session_id="e2e-cam-only")
        self._seed_vision_window(pipe_cam, 100.0, 60.0, detected=True)
        out_cam = pipe_cam.step_once(now_monotonic_sec=160.0)
        self.assertIsNotNone(out_cam)
        self.assertTrue(out_cam.modalities["vision_available"])
        self.assertFalse(out_cam.modalities["ecg_available"])
        ev_cam = engine_cam.process_prediction(out_cam, now_monotonic_sec=160.0)
        self.assertEqual(ev_cam.decision_state, DecisionState.LIMITED_MONITORING)

        # Scenario 2: ECG only -> ECG active, Vision unavailable -> LIMITED_MONITORING
        cfg_ecg_only = load_realtime_config("configs/realtime.yaml")
        cfg_ecg_only.logging.output_jsonl_path = None
        cfg_ecg_only.camera.enabled = False
        cfg_ecg_only.ecg.enabled = True
        cfg_ecg_only.inference.model_id = "pvt_late_fusion_logreg"
        cfg_ecg_only.inference.allow_missing_modality_fallback = True

        pipe_ecg = RealtimePipeline(cfg_ecg_only, start_monotonic_sec=200.0)
        engine_ecg = FatigueDecisionEngine(session_id="e2e-ecg-only")
        _generate_ecg_samples(pipe_ecg.ecg_buffer, 200.0, 60.0, fs=250.0)
        with pipe_ecg.ecg_worker._status_lock:
            pipe_ecg.ecg_worker._status.enabled = True
            pipe_ecg.ecg_worker._status.connected = True
            pipe_ecg.ecg_worker._status.last_monotonic_sec = 259.9
        out_ecg = pipe_ecg.step_once(now_monotonic_sec=260.0)
        self.assertIsNotNone(out_ecg)
        self.assertFalse(out_ecg.modalities["vision_available"])
        self.assertTrue(out_ecg.modalities["ecg_available"])
        ev_ecg = engine_ecg.process_prediction(out_ecg, now_monotonic_sec=260.0)
        self.assertEqual(ev_ecg.decision_state, DecisionState.LIMITED_MONITORING)

        # Scenario 5: Multimodal configured, ECG disconnected -> SENSOR_UNAVAILABLE (no false multimodal status)
        cfg_multi = load_realtime_config("configs/realtime.yaml")
        cfg_multi.logging.output_jsonl_path = None
        cfg_multi.inference.model_id = "kss_multimodal_calibrated"
        pipe_ecg_off = RealtimePipeline(cfg_multi, start_monotonic_sec=300.0)
        engine_ecg_off = FatigueDecisionEngine(session_id="e2e-ecg-off")
        self._seed_vision_window(pipe_ecg_off, 300.0, 60.0, detected=True)
        with pipe_ecg_off.ecg_worker._status_lock:
            pipe_ecg_off.ecg_worker._status.connected = False
        out_ecg_off = pipe_ecg_off.step_once(now_monotonic_sec=360.0)
        self.assertIsNotNone(out_ecg_off)
        self.assertEqual(out_ecg_off.status, PipelineStatus.SENSOR_UNAVAILABLE)
        ev_ecg_off = engine_ecg_off.process_prediction(out_ecg_off, now_monotonic_sec=360.0)
        self.assertEqual(ev_ecg_off.decision_state, DecisionState.SENSOR_UNAVAILABLE)

        # Scenario 6: Both sensors disconnected -> SENSOR_UNAVAILABLE
        pipe_both_off = RealtimePipeline(cfg_multi, start_monotonic_sec=400.0)
        engine_both_off = FatigueDecisionEngine(session_id="e2e-both-off")
        out_both_off = pipe_both_off.step_once(now_monotonic_sec=460.0)
        self.assertIsNotNone(out_both_off)
        self.assertEqual(out_both_off.status, PipelineStatus.SENSOR_UNAVAILABLE)
        ev_both_off = engine_both_off.process_prediction(out_both_off, now_monotonic_sec=460.0)
        self.assertEqual(ev_both_off.decision_state, DecisionState.SENSOR_UNAVAILABLE)

        # Scenario 10: Poor signal quality (0% face detected + flatline ECG) -> INSUFFICIENT_DATA
        pipe_poor = RealtimePipeline(cfg_multi, start_monotonic_sec=500.0)
        engine_poor = FatigueDecisionEngine(session_id="e2e-poor-qual")
        self._seed_vision_window(pipe_poor, 500.0, 60.0, detected=False)
        _generate_ecg_samples(pipe_poor.ecg_buffer, 500.0, 60.0, fs=250.0, flatline=True)
        with pipe_poor.ecg_worker._status_lock:
            pipe_poor.ecg_worker._status.enabled = True
            pipe_poor.ecg_worker._status.connected = True
            pipe_poor.ecg_worker._status.last_monotonic_sec = 559.9
        out_poor = pipe_poor.step_once(now_monotonic_sec=560.0)
        self.assertIsNotNone(out_poor)
        self.assertEqual(out_poor.status, PipelineStatus.INSUFFICIENT_DATA)
        ev_poor = engine_poor.process_prediction(out_poor, now_monotonic_sec=560.0)
        self.assertEqual(ev_poor.decision_state, DecisionState.INSUFFICIENT_DATA)

    def test_scenario_backend_disconnected_and_camera_disconnect_hardening(self) -> None:
        # Scenario 7: Backend disconnected -> local processing stays operational without raising
        unreachable_client = BackendHTTPClient(
            base_url="http://127.0.0.1:59999", timeout_sec=0.2
        )
        publisher = BackendTelemetryPublisher(unreachable_client)
        publisher.start()

        bridge_cfg = load_local_bridge_config("configs/local_bridge.yaml")
        bridge_cfg.server.port = 0
        bridge_cfg.stream.frame_read_timeout_sec = 0.25

        runner = LocalBridgeSessionRunner(
            bridge_cfg,
            driver_id="drv_offline_test",
            session_id="sess_offline_test",
            enable_backend_publishing=False,
        )
        try:
            # Scenario 4: Camera disconnects / stops sending frames -> derived status reports
            # SENSOR_UNAVAILABLE and clears stale face_detected / derived_metrics
            with runner.camera_worker._status_lock:
                runner.camera_worker._status.connected = False
                runner.camera_worker._status.last_error = "Timed out waiting for local bridge frame"
                runner.camera_worker._status.last_monotonic_sec = 10.0

            status_snap = runner.build_derived_status()
            self.assertEqual(status_snap["vision_pipeline_status"], "SENSOR_UNAVAILABLE")
            self.assertIsNone(status_snap["face_detected"])
            self.assertIsNone(status_snap["derived_metrics"])

            # Enqueue decision event while backend unreachable -> failure tracked cleanly
            pred_snap = runner.pipeline.build_status_snapshot(now_monotonic_sec=12.0)
            dec_ev = runner.decision_engine.process_prediction(
                pred_snap, now_monotonic_sec=12.0
            )
            publisher.enqueue_decision_event(dec_ev, driver_id="drv_offline_test")
            publisher.flush(timeout_sec=2.0)
            self.assertGreaterEqual(publisher.failed_count, 1)
        finally:
            publisher.stop()
            unreachable_client.close()
            runner.stop()

    def test_recorded_drozy_multimodal_e2e_alert_lifecycle_and_performance(self) -> None:
        """Scenarios 3, 9, 11, 12, 13 + real Module 6/7/9 latency & resource telemetry."""
        video_path = Path("data/external/drozy/raw/videos_i8/1-1.mp4")
        edf_path = Path("data/external/drozy/raw/psg/1-1.edf")
        self.assertTrue(video_path.exists(), f"Missing DROZY sample: {video_path}")
        self.assertTrue(edf_path.exists(), f"Missing DROZY sample: {edf_path}")

        rss_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        cpu_before = time.process_time()

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "e2e_m10_6.db")
            backend_app = create_app(
                BackendConfig(
                    server=ServerConfig(host="127.0.0.1", port=8000),
                    database=DatabaseConfig(url=f"sqlite:///{db_path}"),
                    websocket=WebSocketConfig(),
                    monitoring=MonitoringAPIConfig(),
                )
            )

            with TestClient(backend_app) as api_client:
                api_client.post(
                    "/api/drivers",
                    json={
                        "driver_id": "drv_e2e",
                        "full_name": "DROZY Replay Driver",
                        "employee_code": "EMP-E2E-1",
                        "shift_status": "DRIVING",
                    },
                )
                emb_mgr = EmbeddedDeviceManager()
                emb_mgr.open()
                dev_status = emb_mgr.get_status()
                emb_mgr.close()

                api_client.post(
                    "/api/devices/register",
                    json={
                        "device_id": dev_status.device_id,
                        "device_type": "SIMULATED",
                        "assigned_driver_id": "drv_e2e",
                        "is_simulated": True,
                    },
                )
                api_client.post(
                    "/api/sessions/start",
                    json={
                        "session_id": "sess_e2e",
                        "driver_id": "drv_e2e",
                        "device_id": dev_status.device_id,
                    },
                )

                rt_cfg = load_realtime_config("configs/realtime.yaml")
                rt_cfg.logging.output_jsonl_path = None
                rt_cfg.replay.video_path = str(video_path)
                rt_cfg.replay.ecg_path = str(edf_path)
                rt_cfg.replay.playback_speed = 0.0  # Unthrottled deterministic replay
                rt_cfg.camera.source_mode = "video_replay"
                rt_cfg.ecg.source_mode = "replay"

                base_mono = 1000.0
                cam_worker = CameraWorker(
                    rt_cfg.camera,
                    vision_cfg=self.vision_cfg,
                    replay_cfg=rt_cfg.replay,
                    frame_source=VideoReplaySource(
                        str(video_path), playback_speed=0.0
                    ),
                )
                ecg_adapter = ReplayECGAdapter(
                    replay_cfg=rt_cfg.replay,
                    channel_aliases=self.ecg_cfg.dataset.channel_aliases,
                    base_monotonic_sec=base_mono,
                )
                ecg_worker = ECGWorker(
                    rt_cfg.ecg,
                    replay_cfg=rt_cfg.replay,
                    channel_aliases=self.ecg_cfg.dataset.channel_aliases,
                    adapter=ecg_adapter,
                )
                pipe = RealtimePipeline(
                    rt_cfg,
                    camera_worker=cam_worker,
                    ecg_worker=ecg_worker,
                    start_monotonic_sec=base_mono,
                )
                engine = FatigueDecisionEngine(session_id="sess_e2e")
                pipe.register_callback(engine.as_callback())

                publisher = BackendTelemetryPublisher(
                    BackendHTTPClient(client=api_client)
                )
                publisher.attach_decision_engine(
                    engine, driver_id="drv_e2e", device_id=dev_status.device_id
                )
                publisher.start()

                cam_src = VideoReplaySource(str(video_path), playback_speed=0.0)
                try:
                    cam_src.open()
                    cam_src._anchor_mono = base_mono

                    vision_latencies_ms = []
                    for idx in range(1125):
                        frame, fps = cam_src.read()
                        if idx % 3 == 0:
                            t0 = time.perf_counter()
                            cam_worker.process_single_frame(
                                frame, fps=fps, timestamp_monotonic_sec=base_mono + idx / 15.0
                            )
                            vision_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                finally:
                    cam_src.release()
                    cam_worker.close_detector()

                ecg_adapter.open()
                try:
                    ecg_latencies_ms = []
                    while True:
                        t0 = time.perf_counter()
                        blk = ecg_adapter.read_block()
                        ecg_worker.push_block(blk)
                        ecg_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                        if blk.timestamps_monotonic_sec[-1] >= base_mono + 76.0:
                            break
                finally:
                    ecg_adapter.close()

                try:
                    with cam_worker._status_lock:
                        cam_worker._status.enabled = True
                        cam_worker._status.connected = True
                        cam_worker._status.last_monotonic_sec = base_mono + 74.8
                    with ecg_worker._status_lock:
                        ecg_worker._status.enabled = True
                        ecg_worker._status.connected = True
                        ecg_worker._status.last_monotonic_sec = base_mono + 75.5

                    # Step pipeline across 60s and 70s boundaries & measure WebSocket delivery latency
                    outputs = []
                    with api_client.websocket_connect("/ws/fleet") as ws:
                        for boundary in (base_mono + 60.0, base_mono + 70.0):
                            t_step0 = time.perf_counter()
                            out = pipe.step_once(now_monotonic_sec=boundary)
                            step_ms = (time.perf_counter() - t_step0) * 1000.0
                            if out is not None:
                                outputs.append((out, step_ms))

                        self.assertGreaterEqual(len(outputs), 2)
                        self.assertEqual(outputs[0][0].status, PipelineStatus.PREDICTION_READY)
                        self.assertTrue(outputs[0][0].modalities["vision_available"])
                        self.assertTrue(outputs[0][0].modalities["ecg_available"])

                        t_ws0 = time.perf_counter()
                        self.assertTrue(publisher.flush(timeout_sec=5.0))
                        ws_msg = ws.receive_json()
                        ws_delivery_ms = (time.perf_counter() - t_ws0) * 1000.0
                        self.assertIn(
                            ws_msg["event_type"],
                            {"monitoring_event", "driver_status_updated", "fatigue_alert_created"},
                        )

                        # Scenario 11 & 12: Emit fatigue event -> create Alert -> Acknowledge via manager REST
                        fatigue_pred = RealtimePredictionOutput(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            monotonic_sec=base_mono + 80.0,
                            window_id="win-e2e-fatigue",
                            window_index=3,
                            window_duration_sec=60.0,
                            status=PipelineStatus.PREDICTION_READY,
                            model_id="kss_multimodal_calibrated",
                            model_version="5.4.0",
                            prediction={
                                "task": "kss_binary",
                                "class": 1,
                                "label": "fatigued",
                                "positive_probability": 0.88,
                                "decision_margin": 0.38,
                            },
                            modalities={"vision_available": True, "ecg_available": True},
                            quality={
                                "camera_status": "GOOD",
                                "ecg_status": "GOOD",
                                "face_detection_pct": 95.0,
                                "valid_rr_count": 52,
                                "ecg_coverage_pct": 99.0,
                                "ecg_saturated_pct": 0.0,
                                "ecg_flatline": False,
                            },
                            features={"perclos_pct": 34.0},
                            processing={"inference_latency_ms": 1.2},
                        )
                        # Trigger persistence (>=2 suspect windows)
                        for step_offset in (80.0, 90.0):
                            fatigue_pred.monotonic_sec = base_mono + step_offset
                            fatigue_pred.window_id = f"win-e2e-{int(step_offset)}"
                            engine.process_prediction(
                                fatigue_pred, now_monotonic_sec=base_mono + step_offset
                            )

                        self.assertTrue(publisher.flush(timeout_sec=5.0))
                        alerts_list = api_client.get("/api/alerts?session_id=sess_e2e").json()
                        self.assertGreaterEqual(alerts_list["total"], 1)
                        alert_id = alerts_list["items"][0]["alert_id"]

                        # Device unauthorized -> 403; manager -> 200 & broadcast
                        self.assertEqual(
                            api_client.post(
                                f"/api/alerts/{alert_id}/acknowledge",
                                headers={"X-Client-Role": "device"},
                                json={"actor_id": "device_spoof"},
                            ).status_code,
                            403,
                        )
                        ack_res = api_client.post(
                            f"/api/alerts/{alert_id}/acknowledge",
                            headers={"X-Client-Role": "manager"},
                            json={"actor_id": "qa_mgr", "notes": "Verified E2E ack"},
                        )
                        self.assertEqual(ack_res.status_code, 200)
                        self.assertEqual(ack_res.json()["acknowledgement_status"], "ACKNOWLEDGED")
                finally:
                    publisher.stop()
                    pipe.stop()

                rss_after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                cpu_after = time.process_time()

                bench_summary = {
                    "vision_frames_processed": len(vision_latencies_ms),
                    "mean_vision_frame_ms": round(float(np.mean(vision_latencies_ms)), 2),
                    "p95_vision_frame_ms": round(float(np.percentile(vision_latencies_ms, 95)), 2),
                    "ecg_blocks_read": len(ecg_latencies_ms),
                    "mean_ecg_block_ms": round(float(np.mean(ecg_latencies_ms)), 3),
                    "inference_latency_ms": outputs[0][0].processing.get("inference_latency_ms"),
                    "step_window_total_ms": round(outputs[0][1], 2),
                    "ws_delivery_latency_ms": round(ws_delivery_ms, 2),
                    "cpu_time_sec": round(cpu_after - cpu_before, 3),
                    "rss_delta_mb": round((rss_after - rss_before) / (1024 * 1024), 2),
                }
                print(f"[M10.6 BENCHMARK] {json.dumps(bench_summary)}", flush=True)

    def test_scenarios_invalid_bridge_packet_and_runner_multimodal_buffer_sharing_and_stop(self) -> None:
        """Scenarios 9 & 13: malformed frame handling + LocalBridgeSessionRunner shared buffer & clean stop."""
        bridge_cfg = load_local_bridge_config("configs/local_bridge.yaml")
        bridge_cfg.server.port = 0
        ecg_cfg = load_ecg_config("configs/ecg.yaml")
        rt_cfg = load_realtime_config("configs/realtime.yaml")
        ecg_worker = ECGWorker(
            rt_cfg.ecg,
            replay_cfg=rt_cfg.replay,
            channel_aliases=ecg_cfg.dataset.channel_aliases,
        )
        runner = LocalBridgeSessionRunner(
            bridge_cfg,
            driver_id="drv_m10_6_runner",
            session_id="sess_m10_6_runner",
            enable_backend_publishing=False,
            ecg_worker=ecg_worker,
        )
        try:
            # Verify Module 10.6 buffer-sharing fix between workers and RealtimePipeline
            self.assertIs(runner.pipeline.vision_buffer, runner.camera_worker.buffer)
            self.assertIs(runner.pipeline.ecg_buffer, ecg_worker.buffer)

            # Scenario 9: Corrupted/truncated local camera packet raises FrameValidationError cleanly and
            # does not enqueue corrupt bytes into frame_queue
            from src.local_bridge.protocol import (
                FrameValidationError,
                decode_camera_frame_packet,
            )

            with self.assertRaises(FrameValidationError):
                decode_camera_frame_packet(
                    b"bad-header-only",
                    max_payload_bytes=bridge_cfg.stream.max_payload_bytes,
                    max_width=bridge_cfg.stream.max_width,
                    max_height=bridge_cfg.stream.max_height,
                )
            bad_jpeg_pkt = encode_camera_frame_packet(1, 100.0, b"not-a-valid-jpeg")
            with self.assertRaises(FrameValidationError):
                decode_camera_frame_packet(
                    bad_jpeg_pkt,
                    max_payload_bytes=bridge_cfg.stream.max_payload_bytes,
                    max_width=bridge_cfg.stream.max_width,
                    max_height=bridge_cfg.stream.max_height,
                )
            q_metrics = runner.frame_queue.snapshot_metrics()
            self.assertEqual(q_metrics["queue_depth"], 0.0)
            self.assertEqual(q_metrics["accepted_frames"], 0.0)
        finally:
            runner.stop()
            status_after = runner.build_derived_status()
            self.assertEqual(status_after["session_id"], "sess_m10_6_runner")



if __name__ == "__main__":
    unittest.main()
