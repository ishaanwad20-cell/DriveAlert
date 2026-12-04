"""CLI entry point for launching the DriveAlert Module 10.5 Local Camera Bridge."""

from __future__ import annotations

import argparse
import signal
import sys
import time

from src.local_bridge.config import load_local_bridge_config
from src.local_bridge.runner import LocalBridgeSessionRunner


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Run the loopback-only DriveAlert local browser camera bridge "
            "(feeds Module 6/7 without exposing raw footage to Module 9)."
        )
    )
    parser.add_argument(
        "--config",
        default="configs/local_bridge.yaml",
        help="Path to local bridge YAML configuration.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Override loopback port (default: 8765).",
    )
    parser.add_argument(
        "--driver-id",
        default=None,
        help="Optional Module 9 driver_id for derived event association.",
    )
    parser.add_argument(
        "--device-id",
        default=None,
        help="Optional Module 9 device_id for derived event association.",
    )
    parser.add_argument(
        "--session-id",
        default=None,
        help="Optional active Module 9 session_id for DecisionEvent ingestion.",
    )
    parser.add_argument(
        "--no-backend",
        action="store_true",
        help="Run Module 6/7 locally without forwarding derived events to Module 9.",
    )
    args = parser.parse_args()

    cfg = load_local_bridge_config(args.config)
    if args.port is not None:
        cfg.server.port = args.port
        cfg.validate()

    runner = LocalBridgeSessionRunner(
        cfg,
        driver_id=args.driver_id,
        device_id=args.device_id,
        session_id=args.session_id,
        enable_backend_publishing=not args.no_backend,
    )

    token = runner.start()
    print(
        "\nDriveAlert Module 10.5 Local Camera Bridge Ready\n"
        f"  Loopback WS   : ws://{cfg.server.host}:{runner.server.bound_port}{cfg.server.path}\n"
        f"  Allowed Origin: {', '.join(cfg.server.allowed_origins)}\n"
        f"  Pairing Token : {token}\n"
        "  Privacy       : Raw frames stay on 127.0.0.1 in RAM (never stored or sent to Module 9)\n"
        "Press Ctrl+C to stop.\n",
        flush=True,
    )

    running = True

    def _handle_signal(_sig: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    try:
        while running:
            time.sleep(0.5)
    finally:
        runner.stop()


if __name__ == "__main__":
    main()
