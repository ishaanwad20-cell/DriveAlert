"""FastAPI route modules for the DriveAlert centralized fleet backend."""

from src.backend.api import (
    alerts,
    devices,
    drivers,
    health,
    monitoring,
    sessions,
    websocket,
)

__all__ = [
    "alerts",
    "devices",
    "drivers",
    "health",
    "monitoring",
    "sessions",
    "websocket",
]
