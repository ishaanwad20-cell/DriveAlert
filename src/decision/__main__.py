"""CLI runner connecting Module 6 real-time/replay pipeline to Module 7 decision engine."""

import argparse
from typing import Optional, Sequence

from src.decision.config import load_decision_config
from src.decision.engine import FatigueDecisionEngine
from src.decision.types import DecisionEvent
from src.realtime.config import load_realtime_config, validate_realtime_config
from src.realtime.monitor import RealtimeMonitor
from src.realtime.pipeline import RealtimePipeline


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Launch Module 6 + Module 7 integrated monitoring or deterministic replay."""
    parser = argparse.ArgumentParser(
        description="DriveAlert Module 7 Integrated Decision Engine & Alert Manager"
    )
    parser.add_argument("--realtime-config", default="configs/realtime.yaml")
    parser.add_argument("--decision-config", default="configs/decision.yaml")
    parser.add_argument("--model", default=None, help="Override inference.model_id.")
    parser.add_argument("--video-replay", default=None, help="Path to .mp4/.avi recording.")
    parser.add_argument("--ecg-replay", default=None, help="Path to .edf/.csv recording.")
    parser.add_argument("--serial-port", default=None, help="Explicit serial device path.")
    parser.add_argument("--playback-speed", type=float, default=None)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args(argv)

    rt_cfg = load_realtime_config(args.realtime_config)
    if args.model:
        rt_cfg.inference.model_id = args.model
    if args.video_replay:
        rt_cfg.camera.source_mode = "video_replay"
        rt_cfg.replay.video_path = args.video_replay
    if args.ecg_replay:
        rt_cfg.ecg.source_mode = "replay"
        rt_cfg.replay.ecg_path = args.ecg_replay
    if args.serial_port:
        rt_cfg.ecg.source_mode = "serial"
        rt_cfg.ecg.serial.port = args.serial_port
    if args.playback_speed is not None:
        rt_cfg.replay.playback_speed = float(args.playback_speed)
    if args.headless:
        rt_cfg.display.enabled = False
    validate_realtime_config(rt_cfg)

    dec_cfg = load_decision_config(args.decision_config)

    def _on_decision(ev: DecisionEvent) -> None:
        if args.headless:
            print(ev.to_json(), flush=True)

    engine = FatigueDecisionEngine(dec_cfg, on_decision=_on_decision)
    pipeline = RealtimePipeline(rt_cfg=rt_cfg)
    pipeline.register_callback(engine.as_callback())

    monitor = RealtimeMonitor(pipeline, decision_engine=engine)
    monitor.run(display=rt_cfg.display.enabled, duration_sec=args.duration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
