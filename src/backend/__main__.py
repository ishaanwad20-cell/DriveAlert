"""CLI entry point for running the DriveAlert fleet backend with Uvicorn."""

from __future__ import annotations

import argparse

import uvicorn

from src.backend.config import load_backend_config
from src.backend.main import create_app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the DriveAlert centralized fleet backend server."
    )
    parser.add_argument(
        "--config",
        default="configs/backend.yaml",
        help="Path to backend YAML configuration file.",
    )
    parser.add_argument("--host", default=None, help="Override bind host.")
    parser.add_argument(
        "--port", type=int, default=None, help="Override bind port."
    )
    parser.add_argument(
        "--log-level", default=None, help="Override Uvicorn log level."
    )
    args = parser.parse_args()

    cfg = load_backend_config(args.config)
    application = create_app(cfg)
    uvicorn.run(
        application,
        host=args.host or cfg.server.host,
        port=args.port or cfg.server.port,
        log_level=args.log_level or getattr(cfg.server, "log_level", "info"),
    )


if __name__ == "__main__":
    main()
