"""WebSocket endpoint for real-time fleet monitoring broadcasts."""

from __future__ import annotations

from fastapi import APIRouter, WebSocket


router = APIRouter(tags=["WebSocket"])


@router.websocket("/ws/fleet")
async def fleet_websocket(websocket: WebSocket) -> None:
    """Real-time broadcast feed for connected fleet dashboard clients."""
    ws_manager = websocket.app.state.ws_manager
    await ws_manager.handle_client(websocket)
