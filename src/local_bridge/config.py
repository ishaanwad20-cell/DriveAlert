"""Configuration schema and strict loopback validation for Module 10.5 local bridge."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Union

import yaml


ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


@dataclass
class BridgeServerConfig:
    """Loopback WebSocket server and origin settings."""

    host: str = "127.0.0.1"
    port: int = 8765
    path: str = "/ws/camera"
    allowed_origins: List[str] = field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ]
    )
    max_connections: int = 1
    auth_timeout_sec: float = 5.0
    inactivity_timeout_sec: float = 15.0


@dataclass
class BridgePairingConfig:
    """Short-lived ephemeral local pairing settings."""

    token_ttl_sec: float = 300.0


@dataclass
class BridgeStreamConfig:
    """Strict frame validation, payload ceiling, and bounded queue parameters."""

    max_width: int = 1280
    max_height: int = 720
    max_payload_bytes: int = 1_048_576
    target_fps: float = 10.0
    queue_maxsize: int = 5
    frame_read_timeout_sec: float = 3.0
    stale_frame_age_sec: float = 2.0


@dataclass
class BridgePipelineConfig:
    """Module 6 / 7 / 9 integration references for the local bridge runner."""

    realtime_config_path: str = "configs/realtime.yaml"
    decision_config_path: str = "configs/decision.yaml"
    ecg_enabled: bool = False
    backend_base_url: str = "http://127.0.0.1:8000"


@dataclass
class LocalBridgeConfig:
    """Top-level configuration for Module 10.5 Local Camera Bridge."""

    server: BridgeServerConfig = field(default_factory=BridgeServerConfig)
    pairing: BridgePairingConfig = field(default_factory=BridgePairingConfig)
    stream: BridgeStreamConfig = field(default_factory=BridgeStreamConfig)
    pipeline: BridgePipelineConfig = field(default_factory=BridgePipelineConfig)

    def validate(self) -> None:
        host_norm = self.server.host.strip().lower()
        if host_norm not in ALLOWED_LOOPBACK_HOSTS:
            raise ValueError(
                f"Local bridge host '{self.server.host}' forbidden; must bind strictly to loopback ({sorted(ALLOWED_LOOPBACK_HOSTS)})"
            )
        if not (0 <= self.server.port <= 65535):
            raise ValueError(f"Invalid bridge port: {self.server.port}")
        if not self.server.allowed_origins:
            raise ValueError("allowed_origins must contain at least one local origin")
        if self.server.max_connections != 1:
            raise ValueError("max_connections must remain 1 for single-driver stream")
        if self.stream.max_width <= 0 or self.stream.max_height <= 0:
            raise ValueError("max_width and max_height must be positive")
        if self.stream.max_payload_bytes <= 0:
            raise ValueError("max_payload_bytes must be positive")
        if self.stream.queue_maxsize < 1:
            raise ValueError("queue_maxsize must be >= 1")
        if self.stream.target_fps <= 0.0:
            raise ValueError("target_fps must be > 0")
        if self.pairing.token_ttl_sec <= 0.0:
            raise ValueError("pairing.token_ttl_sec must be > 0")


def load_local_bridge_config(
    config_path: Union[str, Path] = "configs/local_bridge.yaml",
) -> LocalBridgeConfig:
    """Load and validate Module 10.5 local bridge YAML config."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Local bridge config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    srv = raw.get("server", {})
    pair = raw.get("pairing", {})
    strm = raw.get("stream", {})
    pipe = raw.get("pipeline", {})

    cfg = LocalBridgeConfig(
        server=BridgeServerConfig(
            host=str(srv.get("host", "127.0.0.1")),
            port=int(srv.get("port", 8765)),
            path=str(srv.get("path", "/ws/camera")),
            allowed_origins=[
                str(origin)
                for origin in srv.get(
                    "allowed_origins",
                    ["http://127.0.0.1:5173", "http://localhost:5173"],
                )
            ],
            max_connections=int(srv.get("max_connections", 1)),
            auth_timeout_sec=float(srv.get("auth_timeout_sec", 5.0)),
            inactivity_timeout_sec=float(srv.get("inactivity_timeout_sec", 15.0)),
        ),
        pairing=BridgePairingConfig(
            token_ttl_sec=float(pair.get("token_ttl_sec", 300.0)),
        ),
        stream=BridgeStreamConfig(
            max_width=int(strm.get("max_width", 1280)),
            max_height=int(strm.get("max_height", 720)),
            max_payload_bytes=int(strm.get("max_payload_bytes", 1_048_576)),
            target_fps=float(strm.get("target_fps", 10.0)),
            queue_maxsize=int(strm.get("queue_maxsize", 5)),
            frame_read_timeout_sec=float(strm.get("frame_read_timeout_sec", 3.0)),
            stale_frame_age_sec=float(strm.get("stale_frame_age_sec", 2.0)),
        ),
        pipeline=BridgePipelineConfig(
            realtime_config_path=str(
                pipe.get("realtime_config_path", "configs/realtime.yaml")
            ),
            decision_config_path=str(
                pipe.get("decision_config_path", "configs/decision.yaml")
            ),
            ecg_enabled=bool(pipe.get("ecg_enabled", False)),
            backend_base_url=str(
                pipe.get("backend_base_url", "http://127.0.0.1:8000")
            ),
        ),
    )
    cfg.validate()
    return cfg
