"""FastAPI route modules for the DriveAlert centralized fleet backend."""

from src.backend.api import (
    alerts,
    availability,
    devices,
    dispatch,
    drivers,
    health,
    monitoring,
    sessions,
    shifts,
    websocket,
)

__all__ = [
    "alerts",
    "availability",
    "devices",
    "dispatch",
    "drivers",
    "health",
    "monitoring",
    "sessions",
    "shifts",
    "websocket",
]
