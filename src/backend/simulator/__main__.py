"""CLI entry point for running the DriveAlert simulated multi-device fleet."""

from __future__ import annotations

import argparse
import json

from src.backend.simulator.fleet_simulator import (
    FleetSimulationConfig,
    run_fleet_simulation,
)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulate multiple concurrent DriveAlert devices against the fleet backend."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Running DriveAlert backend base URL.",
    )
    parser.add_argument(
        "--devices", type=int, default=3, help="Number of simulated fleet devices."
    )
    parser.add_argument(
        "--cycles", type=int, default=5, help="Monitoring window cycles per device."
    )
    parser.add_argument(
        "--interval-sec",
        type=float,
        default=0.2,
        help="Pause between telemetry cycles in seconds.",
    )
    args = parser.parse_args()

    summary = run_fleet_simulation(
        FleetSimulationConfig(
            base_url=args.base_url,
            num_devices=max(1, args.devices),
            cycles=max(1, args.cycles),
            interval_sec=max(0.0, args.interval_sec),
        )
    )
    print(json.dumps(summary.__dict__, indent=2))


if __name__ == "__main__":
    main()
