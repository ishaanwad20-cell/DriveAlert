"""FastAPI application factory for the DriveAlert fleet monitoring backend."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Ensure ORM models are imported before Base.metadata.create_all
from src.backend import models as _models  # noqa: F401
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
from src.backend.config import BackendConfig, load_backend_config
from src.backend.database import Base, create_db_engine, create_session_factory
from src.backend.services import (
    BackendServiceError,
    ConflictError,
    FleetWebSocketManager,
    NotFoundError,
    ValidationError,
)


def create_app(config: Optional[BackendConfig] = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_config = config or load_backend_config()
    engine = create_db_engine(resolved_config.database)
    session_factory = create_session_factory(engine)
    ws_manager = FleetWebSocketManager(resolved_config.websocket)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        ws_manager.bind_loop(asyncio.get_running_loop())
        Base.metadata.create_all(bind=engine)
        yield
        engine.dispose()

    application = FastAPI(
        title="DriveAlert Fleet Monitoring Backend",
        description=(
            "Centralized fleet monitoring API and real-time WebSocket broadcaster "
            "for multi-device DriveAlert driver fatigue telemetry."
        ),
        version="0.9.0",
        lifespan=lifespan,
    )

    application.state.config = resolved_config
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.state.ws_manager = ws_manager

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_config.server.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(NotFoundError)
    async def _not_found_handler(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": str(exc)},
        )

    @application.exception_handler(ConflictError)
    async def _conflict_handler(_: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc)},
        )

    @application.exception_handler(ValidationError)
    async def _validation_handler(
        _: Request, exc: ValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )

    @application.exception_handler(BackendServiceError)
    async def _service_error_handler(
        _: Request, exc: BackendServiceError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": str(exc)},
        )

    application.include_router(health.router)
    application.include_router(drivers.router)
    application.include_router(devices.router)
    application.include_router(sessions.router)
    application.include_router(monitoring.router)
    application.include_router(alerts.router)
    application.include_router(shifts.router)
    application.include_router(availability.router)
    application.include_router(dispatch.router)
    application.include_router(websocket.router)

    return application


app = create_app()
