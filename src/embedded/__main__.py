"""Host-side simulator and embedded device integration CLI demo for Module 8."""

import argparse
import json
import time
from typing import Optional, Sequence

from src.decision import DecisionConfig, FatigueDecisionEngine, load_decision_config
from src.embedded.config import load_embedded_config, validate_embedded_config
from src.embedded.device_manager import EmbeddedDeviceManager
from src.realtime.buffers import ECGRollingBuffer
from src.realtime.config import load_realtime_config
from src.realtime.ecg_worker import ECGWorker
from src.realtime.types import PipelineStatus, RealtimePredictionOutput


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run host-side simulated ESP32/AD8232 stream into Module 6 ECGWorker + Module 7 alerts."""
    parser = argparse.ArgumentParser(description="DriveAlert Module 8 Embedded Simulator & Bridge CLI")
    parser.add_argument("--config", default="configs/embedded.yaml", help="Embedded YAML config.")
    parser.add_argument("--realtime-config", default="configs/realtime.yaml")
    parser.add_argument("--decision-config", default="configs/decision.yaml")
    parser.add_argument("--duration", type=float, default=4.0, help="Simulator capture seconds.")
    parser.add_argument("--speed", type=float, default=10.0, help="Simulator playback speed multiplier.")
    parser.add_argument(
        "--simulate-fatigue",
        action="store_true",
        help="Inject persistent elevated proxy alerts to verify OLED/buzzer/vibration handling.",
    )
    args = parser.parse_args(argv)

    emb_cfg = load_embedded_config(args.config)
    emb_cfg.serial.mode = "simulator"
    validate_embedded_config(emb_cfg)

    rt_cfg = load_realtime_config(args.realtime_config)
    rt_cfg.ecg.sampling_rate_hz = emb_cfg.ecg_stream.sampling_rate_hz
    dec_cfg: DecisionConfig = load_decision_config(args.decision_config)
    dec_cfg.logging.enabled = False

    manager = EmbeddedDeviceManager(
        emb_cfg,
        start_simulator_thread=True,
        simulator_speed=max(0.1, float(args.speed)),
    )
    ecg_buf = ECGRollingBuffer(retention_sec=90.0)
    ecg_worker = ECGWorker(rt_cfg.ecg, buffer=ecg_buf, adapter=manager.as_ecg_adapter())
    engine = FatigueDecisionEngine(dec_cfg, on_decision=manager.as_decision_callback())

    ecg_worker.start()
    try:
        time.sleep(max(0.5, float(args.duration)))
        if args.simulate_fatigue:
            # Synthesize consecutive high proxy events to demonstrate AlertBridge actuator outputs
            base_t = time.monotonic()
            for step in range(4):
                pred = RealtimePredictionOutput(
                    timestamp="2026-12-04T11:00:00+00:00",
                    monotonic_sec=base_t + step * 10.0,
                    window_id=f"sim-win-{step+1}",
                    window_index=step + 1,
                    window_duration_sec=60.0,
                    status=PipelineStatus.PREDICTION_READY,
                    model_id="simulator_proxy",
                    model_version="1.0.0",
                    prediction={
                        "task": "kss_binary",
                        "class": 1,
                        "label": "Simulated Drowsy Proxy",
                        "probabilities": {"0": 0.12, "1": 0.88},
                        "positive_probability": 0.88,
                        "decision_margin": None,
                    },
                    modalities={
                        "vision_available": True,
                        "ecg_available": True,
                        "model_modality": "multimodal",
                        "is_late_fusion": False,
                    },
                    quality={
                        "camera_status": "GOOD",
                        "ecg_status": "GOOD",
                        "face_detection_pct": 98.0,
                        "valid_rr_count": 50,
                        "ecg_coverage_pct": 100.0,
                        "ecg_flatline": False,
                        "vision_quality_ok": True,
                        "ecg_quality_ok": True,
                    },
                    features={"ear_mean": 0.21, "hr_mean_bpm": 72.0},
                    processing={"window_ready": True, "inference_latency_ms": 1.0},
                )
                engine.process_prediction(pred, now_monotonic_sec=base_t + step * 10.0)
            if manager.simulator is not None:
                manager.simulator.process_inbound_commands()

        summary = {
            "ecg_buffer_stats": ecg_buf.snapshot_stats(),
            "ecg_worker_status": ecg_worker.get_status().health.value,
            "device_status": manager.get_status().to_dict(),
            "decision_summary": engine.get_monitor_summary(),
        }
        print(json.dumps(summary, indent=2))
    finally:
        ecg_worker.stop()
        manager.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
