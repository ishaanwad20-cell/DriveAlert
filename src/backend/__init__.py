"""DriveAlert centralized fleet backend and real-time communication package."""

from src.backend.config import BackendConfig, load_backend_config
from src.backend.main import create_app

__all__ = [
    "BackendConfig",
    "create_app",
    "load_backend_config",
]
