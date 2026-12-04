"""Configuration loading and validation for Module 9 fleet backend."""

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import List, Union

import yaml


@dataclass
class ServerConfig:
    """FastAPI HTTP server and authorization settings."""

    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: List[str] = field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    manager_token_env_var: str = "DRIVEALERT_MANAGER_TOKEN"


@dataclass
class DatabaseConfig:
    """Database engine configuration supporting SQLite prototype and PostgreSQL URLs."""

    url: str = "sqlite:///./data/backend/drivealert_fleet.db"
    echo: bool = False
    pool_pre_ping: bool = True


@dataclass
class WebSocketConfig:
    """Bounded WebSocket fan-out and stale-client limits."""

    heartbeat_interval_sec: float = 20.0
    stale_connection_sec: float = 65.0
    client_send_timeout_sec: float = 2.0
    max_pending_events: int = 100


@dataclass
class MonitoringAPIConfig:
    """Pagination bounds for REST list endpoints."""

    default_page_size: int = 50
    max_page_size: int = 200


@dataclass
class BackendConfig:
    """Top-level Module 9 backend configuration."""

    server: ServerConfig = field(default_factory=ServerConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    websocket: WebSocketConfig = field(default_factory=WebSocketConfig)
    monitoring: MonitoringAPIConfig = field(default_factory=MonitoringAPIConfig)


def load_backend_config(config_path: Union[str, Path] = "configs/backend.yaml") -> BackendConfig:
    """Load backend YAML config cleanly, allowing env override for database URL."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Backend config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    srv = raw.get("server", {})
    db = raw.get("database", {})
    ws = raw.get("websocket", {})
    mon = raw.get("monitoring", {})

    db_url = os.environ.get("DRIVEALERT_DATABASE_URL") or str(
        db.get("url", "sqlite:///./data/backend/drivealert_fleet.db")
    )

    cfg = BackendConfig(
        server=ServerConfig(
            host=str(srv.get("host", "127.0.0.1")),
            port=int(srv.get("port", 8000)),
            cors_origins=[str(x) for x in srv.get("cors_origins", [])],
            manager_token_env_var=str(srv.get("manager_token_env_var", "DRIVEALERT_MANAGER_TOKEN")),
        ),
        database=DatabaseConfig(
            url=db_url,
            echo=bool(db.get("echo", False)),
            pool_pre_ping=bool(db.get("pool_pre_ping", True)),
        ),
        websocket=WebSocketConfig(
            heartbeat_interval_sec=float(ws.get("heartbeat_interval_sec", 20.0)),
            stale_connection_sec=float(ws.get("stale_connection_sec", 65.0)),
            client_send_timeout_sec=float(ws.get("client_send_timeout_sec", 2.0)),
            max_pending_events=int(ws.get("max_pending_events", 100)),
        ),
        monitoring=MonitoringAPIConfig(
            default_page_size=int(mon.get("default_page_size", 50)),
            max_page_size=int(mon.get("max_page_size", 200)),
        ),
    )
    if cfg.monitoring.default_page_size < 1 or cfg.monitoring.max_page_size < cfg.monitoring.default_page_size:
        raise ValueError("Invalid pagination limits in backend configuration.")
    if cfg.websocket.max_pending_events < 1:
        raise ValueError("websocket.max_pending_events must be >= 1.")
    return cfg
