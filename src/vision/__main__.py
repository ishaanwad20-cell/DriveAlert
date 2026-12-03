"""CLI entry point for running the DriveAlert Module 2 computer vision monitor."""

import argparse
import sys

from src.vision.config import load_vision_config
from src.vision.pipeline import DriverVisionMonitor
from src.vision.webcam import WebcamError


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DriveAlert Module 2: Live webcam driver fatigue indicator monitor."
    )
    parser.add_argument(
        "--config",
        default="configs/vision.yaml",
        help="Path to the YAML configuration file (default: configs/vision.yaml).",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional maximum number of frames to process before exiting.",
    )
    parser.add_argument(
        "--no-display",
        action="store_true",
        help="Run pipeline without opening an OpenCV GUI window.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        config = load_vision_config(args.config)
        monitor = DriverVisionMonitor(config=config)
        monitor.run(max_frames=args.max_frames, display=not args.no_display)
        return 0
    except WebcamError as exc:
        print(f"[DriveAlert Webcam Error] {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"[DriveAlert Setup Error] {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
