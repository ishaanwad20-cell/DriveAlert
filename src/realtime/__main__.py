"""CLI entrypoint for DriveAlert Module 6 real-time multimodal monitoring and replay."""

import argparse
import json
from typing import Optional, Sequence

from src.realtime.config import load_realtime_config, validate_realtime_config
from src.realtime.monitor import RealtimeMonitor
from src.realtime.pipeline import RealtimePipeline
from src.realtime.types import RealtimePredictionOutput


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Launch DriveAlert real-time monitoring or deterministic replay from CLI."""
    parser = argparse.ArgumentParser(description="DriveAlert Module 6 Real-Time Multimodal Integration")
    parser.add_argument("--config", default="configs/realtime.yaml", help="Path to realtime YAML config.")
    parser.add_argument("--model", default=None, help="Override inference.model_id (Module 5.4 registry ID).")
    parser.add_argument("--video-replay", default=None, help="Path to recorded video (.avi/.mp4) for camera replay.")
    parser.add_argument("--ecg-replay", default=None, help="Path to recorded ECG (.edf/.csv) for ECG replay.")
    parser.add_argument("--serial-port", default=None, help="Explicit serial device path for physical AD8232/ESP32.")
    parser.add_argument("--playback-speed", type=float, default=None, help="Replay speed multiplier (1.0=real-time, 0.0=max).")
    parser.add_argument("--duration", type=float, default=None, help="Optional run duration in seconds.")
    parser.add_argument("--headless", action="store_true", help="Run without OpenCV GUI and print JSON per emitted window.")
    args = parser.parse_args(argv)

    cfg = load_realtime_config(args.config)
    if args.model:
        cfg.inference.model_id = args.model
    if args.video_replay:
        cfg.camera.source_mode = "video_replay"
        cfg.replay.video_path = args.video_replay
    if args.ecg_replay:
        cfg.ecg.source_mode = "replay"
        cfg.replay.ecg_path = args.ecg_replay
    if args.serial_port:
        cfg.ecg.source_mode = "serial"
        cfg.ecg.serial.port = args.serial_port
    if args.playback_speed is not None:
        cfg.replay.playback_speed = float(args.playback_speed)
    if args.headless:
        cfg.display.enabled = False
    validate_realtime_config(cfg)

    def _print_pred(out: RealtimePredictionOutput) -> None:
        if args.headless:
            print(out.to_json(), flush=True)

    pipeline = RealtimePipeline(rt_cfg=cfg, on_prediction=_print_pred)
    monitor = RealtimeMonitor(pipeline)
    monitor.run(display=cfg.display.enabled, duration_sec=args.duration)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
