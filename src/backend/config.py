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
class DispatchScoringWeights:
    """Transparent rule-based weights summing to 100.0 points."""

    shift_availability: float = 25.0
    rest_compliance: float = 20.0
    workload_balance: float = 15.0
    device_health: float = 15.0
    assignment_history: float = 15.0
    safety_review: float = 10.0

    def total_weight(self) -> float:
        return (
            self.shift_availability
            + self.rest_compliance
            + self.workload_balance
            + self.device_health
            + self.assignment_history
            + self.safety_review
        )


@dataclass
class DispatchPolicyConfig:
    """Configurable Module 11 prototype operational policy (not legal HOS)."""

    policy_label: str = "PROTOTYPE OPERATIONAL POLICY (NOT LEGAL HOS REGULATION)"
    min_rest_between_shifts_minutes: int = 480
    max_shift_duration_minutes: int = 720
    check_in_grace_minutes: int = 15
    block_on_insufficient_rest: bool = True
    monitoring_freshness_window_sec: int = 300
    device_disconnected_penalizes_only_readiness: bool = True
    require_manager_safety_review_ack: bool = True
    scoring_weights: DispatchScoringWeights = field(
        default_factory=DispatchScoringWeights
    )


def load_dispatch_policy_config(
    config_path: Union[str, Path] = "configs/dispatch_policy.yaml",
) -> DispatchPolicyConfig:
    """Load Module 11 dispatch & shift policy YAML, falling back cleanly to prototype defaults."""
    path = Path(config_path)
    if not path.exists():
        return DispatchPolicyConfig()

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    shift_rules = raw.get("shift_rules", {})
    mon_rules = raw.get("monitoring_rules", {})
    weights_raw = raw.get("dispatch_scoring_weights", {})

    weights = DispatchScoringWeights(
        shift_availability=float(weights_raw.get("shift_availability", 25.0)),
        rest_compliance=float(weights_raw.get("rest_compliance", 20.0)),
        workload_balance=float(weights_raw.get("workload_balance", 15.0)),
        device_health=float(weights_raw.get("device_health", 15.0)),
        assignment_history=float(weights_raw.get("assignment_history", 15.0)),
        safety_review=float(weights_raw.get("safety_review", 10.0)),
    )
    if weights.total_weight() <= 0.0:
        raise ValueError("dispatch_scoring_weights must sum to a positive total.")

    cfg = DispatchPolicyConfig(
        policy_label=str(
            raw.get(
                "policy_label",
                "PROTOTYPE OPERATIONAL POLICY (NOT LEGAL HOS REGULATION)",
            )
        ),
        min_rest_between_shifts_minutes=max(
            0, int(shift_rules.get("min_rest_between_shifts_minutes", 480))
        ),
        max_shift_duration_minutes=max(
            30, int(shift_rules.get("max_shift_duration_minutes", 720))
        ),
        check_in_grace_minutes=max(
            0, int(shift_rules.get("check_in_grace_minutes", 15))
        ),
        block_on_insufficient_rest=bool(
            shift_rules.get("block_on_insufficient_rest", True)
        ),
        monitoring_freshness_window_sec=max(
            10, int(mon_rules.get("monitoring_freshness_window_sec", 300))
        ),
        device_disconnected_penalizes_only_readiness=bool(
            mon_rules.get("device_disconnected_penalizes_only_readiness", True)
        ),
        require_manager_safety_review_ack=bool(
            mon_rules.get("require_manager_safety_review_ack", True)
        ),
        scoring_weights=weights,
    )
    return cfg


@dataclass
class BackendConfig:
    """Top-level Module 9/11 backend configuration."""

    server: ServerConfig = field(default_factory=ServerConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    websocket: WebSocketConfig = field(default_factory=WebSocketConfig)
    monitoring: MonitoringAPIConfig = field(default_factory=MonitoringAPIConfig)
    dispatch_policy: DispatchPolicyConfig = field(
        default_factory=DispatchPolicyConfig
    )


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
        dispatch_policy=load_dispatch_policy_config(
            path.parent / "dispatch_policy.yaml"
        ),
    )
    if cfg.monitoring.default_page_size < 1 or cfg.monitoring.max_page_size < cfg.monitoring.default_page_size:
        raise ValueError("Invalid pagination limits in backend configuration.")
    if cfg.websocket.max_pending_events < 1:
        raise ValueError("websocket.max_pending_events must be >= 1.")
    return cfg
