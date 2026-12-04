"""Health check endpoint."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.backend.dependencies import get_db, get_ws_manager
from src.backend.schemas import HealthResponse
from src.backend.services import FleetWebSocketManager


router = APIRouter(prefix="/api", tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Backend health and readiness probe",
)
def health_check(
    db: Session = Depends(get_db),
    ws_manager: FleetWebSocketManager = Depends(get_ws_manager),
) -> HealthResponse:
    """Verify database connectivity and report active WebSocket clients."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database health check failed",
        ) from exc

    return HealthResponse(
        status="ok",
        database_status="ok",
        websocket_clients=ws_manager.client_count,
        timestamp=datetime.now(timezone.utc),
    )
