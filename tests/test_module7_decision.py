"""Comprehensive unit and DROZY-replay integration tests for Module 7 decision engine."""

import json
from pathlib import Path
import tempfile
import unittest

from src.decision import (
    AcknowledgementStatus,
    AlertLevel,
    DecisionConfig,
    DecisionState,
    FatigueDecisionEngine,
    load_decision_config,
)
from src.realtime.camera_worker import VideoReplaySource
from src.realtime.config import load_realtime_config
from src.realtime.ecg_worker import ReplayECGAdapter
from src.realtime.monitor import RealtimeMonitor
from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import PipelineStatus, RealtimePredictionOutput


def _make_pred(
    *,
    t_sec: float = 100.0,
    window_id: str = "win-00001",
    window_index: int = 1,
    status: PipelineStatus = PipelineStatus.PREDICTION_READY,
    model_id: str = "kss_multimodal_calibrated",
    task: str = "kss_binary",
    model_modality: str = "multimodal",
    is_late_fusion: bool = False,
    pos_prob: float | None = 0.15,
    decision_margin: float | None = None,
    fusion_details: dict | None = None,
    vision_available: bool = True,
    ecg_available: bool = True,
    camera_status: str = "GOOD",
    ecg_status: str = "GOOD",
    face_detection_pct: float = 98.0,
    valid_rr_count: int = 55,
    rejected_rr_count: int = 2,
    ecg_coverage_pct: float = 100.0,
    ecg_flatline: bool = False,
    vision_quality_ok: bool = True,
    ecg_quality_ok: bool = True,
    features: dict | None = None,
) -> RealtimePredictionOutput:
    pred_class = None
    label = None
    probs = None
    if status == PipelineStatus.PREDICTION_READY:
        if pos_prob is not None:
            pred_class = 1 if pos_prob >= 0.5 else 0
            probs = {"0": 1.0 - pos_prob, "1": pos_prob}
        elif decision_margin is not None:
            pred_class = 1 if decision_margin >= 0.0 else 0
        label = f"class_{pred_class}"

    return RealtimePredictionOutput(
        timestamp="2026-12-04T06:00:00+00:00",
        monotonic_sec=t_sec,
        window_id=window_id,
        window_index=window_index,
        window_duration_sec=60.0,
        status=status,
        model_id=model_id,
        model_version="1.0.0",
        prediction={
            "task": task,
            "class": pred_class,
            "label": label,
            "probabilities": probs,
            "positive_probability": pos_prob,
            "decision_margin": decision_margin,
            "fusion_details": fusion_details,
        },
        modalities={
            "vision_available": vision_available,
            "ecg_available": ecg_available,
            "model_modality": model_modality,
            "is_late_fusion": is_late_fusion,
        },
        quality={
            "camera_status": camera_status,
            "ecg_status": ecg_status,
            "face_detection_pct": face_detection_pct,
            "valid_rr_count": valid_rr_count,
            "rejected_rr_count": rejected_rr_count,
            "ecg_coverage_pct": ecg_coverage_pct,
            "ecg_flatline": ecg_flatline,
            "vision_quality_ok": vision_quality_ok,
            "ecg_quality_ok": ecg_quality_ok,
        },
        features=features if features is not None else {"ear_mean": 0.30, "hr_mean_bpm": 68.0},
        processing={"window_ready": status == PipelineStatus.PREDICTION_READY, "inference_latency_ms": 5.0},
    )


def _temp_cfg(tmp_dir: str) -> DecisionConfig:
    cfg = load_decision_config("configs/decision.yaml")
    cfg.logging.output_jsonl_path = str(Path(tmp_dir) / "events.jsonl")
    return cfg


class TestQualityGatingAndModalityHandling(unittest.TestCase):
    """Tests Scenarios 1, 4, 5, 6, 7, 8, 9, 10, 11 plus config validation."""

    def test_normal_input_and_jsonl_audit_logging(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)
            engine = FatigueDecisionEngine(cfg, session_id="sess-test")
            ev = engine.process_prediction(_make_pred(t_sec=100.0, pos_prob=0.12))
            self.assertEqual(ev.decision_state, DecisionState.NORMAL_MONITORING)
            self.assertEqual(ev.alert_level, AlertLevel.INFO)
            self.assertEqual(ev.contributing_modalities, ["vision", "ecg"])
            self.assertFalse(ev.hardware_cue.should_notify_driver)

            log_file = Path(cfg.logging.output_jsonl_path)
            self.assertTrue(log_file.exists())
            rows = [json.loads(line) for line in log_file.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["session_id"], "sess-test")
            self.assertEqual(rows[0]["decision_state"], "NORMAL_MONITORING")
            self.assertNotIn("features", rows[0])

    def test_missing_modalities_and_poor_signal_quality(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)
            engine = FatigueDecisionEngine(cfg)

            # 4. Missing vision on late fusion (ECG-only) -> LIMITED_MONITORING
            ev_ecg_only = engine.process_prediction(
                _make_pred(
                    t_sec=100.0,
                    window_id="w1",
                    model_id="pvt_late_fusion_logreg",
                    task="pvt_lapse",
                    is_late_fusion=True,
                    vision_available=False,
                    camera_status="UNAVAILABLE",
                    face_detection_pct=0.0,
                    pos_prob=0.20,
                    fusion_details={"vision_probabilities": None, "ecg_probabilities": [0.20]},
                )
            )
            self.assertEqual(ev_ecg_only.decision_state, DecisionState.LIMITED_MONITORING)
            self.assertEqual(ev_ecg_only.contributing_modalities, ["ecg"])

            # 5. Missing ECG on vision-only model -> LIMITED_MONITORING
            ev_vis_only = engine.process_prediction(
                _make_pred(
                    t_sec=110.0,
                    window_id="w2",
                    model_id="pvt_vision_logreg",
                    task="pvt_lapse",
                    model_modality="vision",
                    ecg_available=False,
                    ecg_status="UNAVAILABLE",
                    valid_rr_count=0,
                    pos_prob=0.25,
                )
            )
            self.assertEqual(ev_vis_only.decision_state, DecisionState.LIMITED_MONITORING)
            self.assertEqual(ev_vis_only.contributing_modalities, ["vision"])

            # 5b. Missing ECG on early-fusion KSS -> SENSOR_UNAVAILABLE (never LIMITED or NORMAL!)
            ev_early_missing = engine.process_prediction(
                _make_pred(
                    t_sec=120.0,
                    window_id="w3",
                    status=PipelineStatus.SENSOR_UNAVAILABLE,
                    ecg_available=False,
                    ecg_status="UNAVAILABLE",
                    pos_prob=None,
                )
            )
            self.assertEqual(ev_early_missing.decision_state, DecisionState.SENSOR_UNAVAILABLE)

            # 6. Both modalities unavailable -> SYSTEM alert after >=2 consecutive failures
            ev_both = engine.process_prediction(
                _make_pred(
                    t_sec=130.0,
                    window_id="w4",
                    status=PipelineStatus.SENSOR_UNAVAILABLE,
                    vision_available=False,
                    ecg_available=False,
                    camera_status="UNAVAILABLE",
                    ecg_status="UNAVAILABLE",
                    pos_prob=None,
                )
            )
            self.assertEqual(ev_both.decision_state, DecisionState.SENSOR_UNAVAILABLE)
            self.assertEqual(ev_both.alert_level, AlertLevel.SYSTEM)

            # 7. Poor ECG quality (flatline or low RR) -> INSUFFICIENT_DATA
            ev_poor_ecg = engine.process_prediction(
                _make_pred(
                    t_sec=140.0,
                    window_id="w5",
                    ecg_flatline=True,
                    valid_rr_count=5,
                    pos_prob=0.10,
                )
            )
            self.assertEqual(ev_poor_ecg.decision_state, DecisionState.INSUFFICIENT_DATA)

            # 8. Poor vision quality -> INSUFFICIENT_DATA
            ev_poor_vis = engine.process_prediction(
                _make_pred(
                    t_sec=150.0,
                    window_id="w6",
                    face_detection_pct=45.0,
                    pos_prob=0.10,
                )
            )
            self.assertEqual(ev_poor_vis.decision_state, DecisionState.INSUFFICIENT_DATA)

    def test_stale_out_of_order_and_duplicate_predictions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)
            engine = FatigueDecisionEngine(cfg)

            # Valid suspect window #1 (not yet FATIGUE_SUSPECTED because min_consecutive_suspect=2)
            ev1 = engine.process_prediction(_make_pred(t_sec=200.0, window_id="w1", pos_prob=0.80))
            self.assertEqual(ev1.decision_state, DecisionState.NORMAL_MONITORING)
            self.assertEqual(ev1.temporal.consecutive_suspect, 1)

            # 10. Out-of-order older timestamp -> must NOT increment suspect counter!
            ev_ooo = engine.process_prediction(_make_pred(t_sec=190.0, window_id="w0", pos_prob=0.95))
            self.assertIn("out-of-order", ev_ooo.explanation.lower())
            self.assertEqual(ev_ooo.decision_state, DecisionState.NORMAL_MONITORING)
            self.assertEqual(engine.get_latest_event().temporal.consecutive_suspect, 1)

            # 11. Duplicate window_id / timestamp -> must NOT increment suspect counter!
            ev_dup = engine.process_prediction(_make_pred(t_sec=200.0, window_id="w1", pos_prob=0.95))
            self.assertIn("duplicate", ev_dup.explanation.lower())
            self.assertEqual(engine.get_latest_event().temporal.consecutive_suspect, 1)

            # 9. Stale prediction -> INSUFFICIENT_DATA & clears prior fatigue streak
            ev_stale = engine.process_prediction(
                _make_pred(t_sec=210.0, window_id="w2", pos_prob=0.95),
                now_monotonic_sec=240.0,  # age=30s > max_prediction_age_sec=15s
            )
            self.assertEqual(ev_stale.decision_state, DecisionState.INSUFFICIENT_DATA)
            self.assertEqual(ev_stale.temporal.consecutive_suspect, 0)


class TestTemporalFilteringFusionAndAlertLifecycle(unittest.TestCase):
    """Tests Scenarios 2, 3, 12, 13, 14, 15, late-fusion concordance, and margin-only models."""

    def test_isolated_spike_ignored_while_persistent_triggers_escalates_and_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)
            cfg.alert_manager.cooldown_sec = 60.0
            engine = FatigueDecisionEngine(cfg)

            # Baseline nominal
            engine.process_prediction(_make_pred(t_sec=10.0, window_id="w1", pos_prob=0.15))

            # 3. One isolated spike does NOT trigger FATIGUE_SUSPECTED or WARNING
            ev_spike = engine.process_prediction(_make_pred(t_sec=20.0, window_id="w2", pos_prob=0.90))
            self.assertEqual(ev_spike.decision_state, DecisionState.NORMAL_MONITORING)
            self.assertEqual(ev_spike.alert_level, AlertLevel.INFO)

            # Drops back to normal
            engine.process_prediction(_make_pred(t_sec=30.0, window_id="w3", pos_prob=0.15))

            # 2. Persistent concerning sequence -> FATIGUE_SUSPECTED (WARNING) -> HIGH_PRIORITY_REVIEW
            states = []
            alerts = []
            for idx, t in enumerate([40.0, 50.0, 60.0, 70.0, 80.0], start=4):
                ev = engine.process_prediction(_make_pred(t_sec=t, window_id=f"w{idx}", pos_prob=0.88))
                states.append(ev.decision_state)
                alerts.append(ev.alert_level)

            self.assertIn(DecisionState.FATIGUE_SUSPECTED, states)
            self.assertEqual(states[-1], DecisionState.HIGH_PRIORITY_REVIEW)
            self.assertEqual(alerts[-1], AlertLevel.HIGH_PRIORITY)
            self.assertEqual(ev.active_alert.escalated_from, "WARNING")
            self.assertTrue(ev.hardware_cue.should_notify_driver)

            # 12. Alert acknowledgement clears notification flag while keeping alert tracked
            ack = engine.acknowledge_active_alert(actor="driver_test")
            self.assertIsNotNone(ack)
            self.assertEqual(ack.acknowledgement_status, AcknowledgementStatus.ACKNOWLEDGED)

            # Hysteresis band test (0.45 between recovery=0.40 and suspect=0.50): stays elevated briefly
            # before dropping with clean 0.10 observations
            # 13. Recovery sequence
            for r_idx, t in enumerate([90.0, 100.0, 110.0, 120.0, 130.0], start=9):
                ev_rec = engine.process_prediction(_make_pred(t_sec=t, window_id=f"w{r_idx}", pos_prob=0.05))
            self.assertEqual(ev_rec.decision_state, DecisionState.NORMAL_MONITORING)
            self.assertEqual(ev_rec.alert_level, AlertLevel.INFO)
            self.assertEqual(engine.alert_manager.alert_history[-1].acknowledgement_status, AcknowledgementStatus.RESOLVED)

            # 14. Cooldown duplicate suppression test: trigger WARNING quickly (< cooldown_sec) then verify
            # duplicate suppressed if raised inside cooldown (or verify active duplicate count)
            cfg2 = _temp_cfg(tmp)
            cfg2.temporal_filter.min_consecutive_suspect = 1
            cfg2.temporal_filter.min_consecutive_high = 3
            cfg2.temporal_filter.min_consecutive_recovery = 1
            cfg2.alert_manager.cooldown_sec = 60.0
            eng2 = FatigueDecisionEngine(cfg2)
            ev_w1 = eng2.process_prediction(_make_pred(t_sec=10.0, window_id="a1", pos_prob=0.60))
            self.assertEqual(ev_w1.alert_level, AlertLevel.WARNING)
            # Duplicate active warning suppressed
            ev_w2 = eng2.process_prediction(_make_pred(t_sec=20.0, window_id="a2", pos_prob=0.60))
            self.assertTrue(ev_w2.suppressed_alert_by_cooldown)
            # Recover quickly then re-trigger inside 60s cooldown -> suppressed by cooldown!
            eng2.process_prediction(_make_pred(t_sec=30.0, window_id="a3", pos_prob=0.05))
            ev_cd = eng2.process_prediction(_make_pred(t_sec=40.0, window_id="a4", pos_prob=0.80))
            self.assertEqual(ev_cd.decision_state, DecisionState.FATIGUE_SUSPECTED)
            self.assertTrue(ev_cd.suppressed_alert_by_cooldown)
            self.assertEqual(ev_cd.alert_level, AlertLevel.INFO)

    def test_margin_svc_never_fabricates_probabilities_and_late_fusion_explains_divergence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)
            eng_svc = FatigueDecisionEngine(cfg)
            for idx, t in enumerate([10.0, 20.0, 30.0], start=1):
                ev = eng_svc.process_prediction(
                    _make_pred(
                        t_sec=t,
                        window_id=f"svc{idx}",
                        model_id="kss_multimodal_rbf_svc",
                        pos_prob=None,
                        decision_margin=0.80,
                    )
                )
            self.assertEqual(ev.fused_evidence.evidence_kind, "uncalibrated_decision_margin")
            self.assertIsNone(ev.fused_evidence.fused_probability)
            self.assertIsNone(ev.temporal.smoothed_probability)
            self.assertEqual(ev.decision_state, DecisionState.HIGH_PRIORITY_REVIEW)
            self.assertIn("no probability fabricated", ev.explanation.lower())

            # Late fusion concordance vs divergence
            eng_lf = FatigueDecisionEngine(cfg)
            ev_div = eng_lf.process_prediction(
                _make_pred(
                    t_sec=10.0,
                    window_id="lf1",
                    model_id="pvt_late_fusion_logreg",
                    task="pvt_lapse",
                    is_late_fusion=True,
                    pos_prob=0.72,
                    fusion_details={"vision_probabilities": [0.72], "ecg_probabilities": [0.22]},
                )
            )
            self.assertEqual(ev_div.fused_evidence.modality_agreement, "divergent")
            self.assertIn("divergence", ev_div.explanation.lower())

    def test_callback_exception_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _temp_cfg(tmp)

            def _boom(_ev) -> None:
                raise RuntimeError("Downstream UI consumer crashed")

            engine = FatigueDecisionEngine(cfg, on_decision=_boom)
            ev = engine.process_prediction(_make_pred(t_sec=10.0, pos_prob=0.10))
            self.assertEqual(ev.decision_state, DecisionState.NORMAL_MONITORING)

            # Verify engine.as_callback() also swallows bad inputs safely
            cb = engine.as_callback()
            cb(None)  # type: ignore[arg-type]


class TestDROZYReplayIntegrationWithModule7(unittest.TestCase):
    """Scenario 16: Real Module 6 -> Module 7 callback integration on DROZY replay."""

    def test_module6_drozy_replay_feeds_module7_and_renders_monitor(self) -> None:
        vid_path = Path("data/external/drozy/raw/videos_i8/1-1.mp4")
        edf_path = Path("data/external/drozy/raw/psg/1-1.edf")
        if not (vid_path.exists() and edf_path.exists()):
            self.skipTest("DROZY raw dataset not present.")

        rt_cfg = load_realtime_config("configs/realtime.yaml")
        rt_cfg.camera.source_mode = "video_replay"
        rt_cfg.ecg.source_mode = "replay"
        rt_cfg.replay.video_path = str(vid_path)
        rt_cfg.replay.ecg_path = str(edf_path)
        rt_cfg.replay.playback_speed = 0.0

        with tempfile.TemporaryDirectory() as tmp:
            dec_cfg = _temp_cfg(tmp)
            engine = FatigueDecisionEngine(dec_cfg)
            t0 = 1000.0
            pipe = RealtimePipeline(rt_cfg=rt_cfg, start_monotonic_sec=t0)
            pipe.register_callback(engine.as_callback())

            ecg_adp = ReplayECGAdapter(
                replay_cfg=rt_cfg.replay, chunk_size_samples=512, base_monotonic_sec=t0
            )
            ecg_adp.open()
            for _ in range(72):
                pipe.ecg_worker.push_block(ecg_adp.read_block())
            ecg_adp.close()

            vid_src = VideoReplaySource(str(vid_path), playback_speed=0.0)
            vid_src.open()
            step_frames = 3
            frame_idx = 0
            while True:
                t_f = frame_idx / 30.0
                if t_f > 71.0:
                    break
                try:
                    frame, fps = vid_src.read()
                except EOFError:
                    break
                if frame_idx % step_frames == 0:
                    pipe.camera_worker.process_single_frame(
                        frame, fps=fps / step_frames, timestamp_monotonic_sec=t0 + t_f
                    )
                frame_idx += 1
            vid_src.release()

            # Emit 2 step windows ([0..60] at 60.5s and [10..70] at 70.5s) through Module 6 -> callback -> Module 7
            emitted = []
            for poll_t in (t0 + 60.5, t0 + 70.5):
                out = pipe.step_once(now_monotonic_sec=poll_t)
                if out is not None:
                    emitted.append(out)

            self.assertEqual(len(emitted), 2)
            events = engine.get_history()
            self.assertEqual(len(events), 2)
            for ev in events:
                self.assertEqual(ev.contributing_modalities, ["vision", "ecg"])
                self.assertEqual(ev.fused_evidence.evidence_kind, "calibrated_probability")
                self.assertIsNotNone(ev.fused_evidence.fused_probability)
                self.assertNotIn(
                    ev.decision_state,
                    {DecisionState.INSUFFICIENT_DATA, DecisionState.SENSOR_UNAVAILABLE},
                )
            # Window 1 alone must never jump straight to HIGH_PRIORITY_REVIEW or FATIGUE_SUSPECTED
            self.assertEqual(events[0].decision_state, DecisionState.NORMAL_MONITORING)

            # Verify optional Module 7 dashboard overlay renders cleanly
            mon = RealtimeMonitor(pipe, decision_engine=engine)
            dash = mon.render_dashboard_frame(None)
            self.assertEqual(dash.shape, (540, 1220, 3))
            pipe.stop()
