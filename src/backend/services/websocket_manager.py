"""WebSocket connection registry and event broadcaster for ``/ws/fleet``."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any, Dict, List, Optional
import uuid

from fastapi import WebSocket, WebSocketDisconnect

from src.backend.config import WebSocketConfig


LOGGER = logging.getLogger(__name__)


@dataclass
class _FleetClient:
    client_id: str
    websocket: WebSocket
    queue: asyncio.Queue[Dict[str, Any]]
    connected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity_mono: float = field(default_factory=time.monotonic)


class FleetWebSocketManager:
    """Manages multiple ``/ws/fleet`` dashboard WebSocket connections.

    Isolates client send failures and enforces bounded per-client send queues
    so one slow or disconnected client never blocks database persistence or
    other dashboard subscribers.
    """

    def __init__(self, config: Optional[WebSocketConfig] = None) -> None:
        self._config = config or WebSocketConfig()
        self._clients: Dict[str, _FleetClient] = {}
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
        """Bind the running ASGI event loop for thread-safe sync broadcasts."""
        try:
            self._loop = loop or asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    @property
    def client_ids(self) -> List[str]:
        with self._lock:
            return list(self._clients.keys())

    @staticmethod
    def build_envelope(event_type: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Construct the canonical fleet WebSocket event envelope."""
        return {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }

    async def connect(self, websocket: WebSocket) -> str:
        """Accept a WebSocket connection and register its bounded send queue."""
        self.bind_loop(asyncio.get_running_loop())
        await websocket.accept()
        client_id = f"ws_{uuid.uuid4().hex[:12]}"
        client = _FleetClient(
            client_id=client_id,
            websocket=websocket,
            queue=asyncio.Queue(maxsize=self._config.max_pending_events),
        )
        with self._lock:
            self._clients[client_id] = client
        LOGGER.info("Fleet WebSocket client connected: %s", client_id)
        return client_id

    def disconnect(self, client_id: str) -> None:
        """Unregister a WebSocket client cleanly."""
        with self._lock:
            removed = self._clients.pop(client_id, None)
        if removed is not None:
            LOGGER.info("Fleet WebSocket client disconnected: %s", client_id)

    def _enqueue_for_all(self, envelope: Dict[str, Any]) -> int:
        """Deliver an envelope to every connected client's bounded queue."""
        with self._lock:
            clients = list(self._clients.values())

        delivered = 0
        for client in clients:
            try:
                if client.queue.full():
                    # Drop oldest queued message to prevent unbounded memory growth.
                    try:
                        client.queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                client.queue.put_nowait(envelope)
                delivered += 1
            except Exception as exc:  # pragma: no cover - defensive guard
                LOGGER.warning(
                    "Failed queueing message for WebSocket client %s: %s",
                    client.client_id,
                    exc,
                )
        return delivered

    async def broadcast_event(self, event_type: str, data: Dict[str, Any]) -> int:
        """Broadcast an event asynchronously to all connected ``/ws/fleet`` clients."""
        envelope = self.build_envelope(event_type, data)
        return self._enqueue_for_all(envelope)

    def broadcast_from_sync(self, event_type: str, data: Dict[str, Any]) -> bool:
        """Schedule a broadcast safely from a synchronous FastAPI threadpool route."""
        envelope = self.build_envelope(event_type, data)
        loop = self._loop
        if loop is not None and not loop.is_closed() and loop.is_running():
            loop.call_soon_threadsafe(self._enqueue_for_all, envelope)
            return True
        return False

    async def _sender_loop(self, client: _FleetClient, stop_event: asyncio.Event) -> None:
        """Drain client queue and emit periodic heartbeats until stopped."""
        heartbeat_interval = max(float(self._config.heartbeat_interval_sec), 0.1)
        send_timeout = max(float(self._config.client_send_timeout_sec), 0.1)
        stale_sec = max(float(self._config.stale_connection_sec), heartbeat_interval)

        while not stop_event.is_set():
            if time.monotonic() - client.last_activity_mono > stale_sec:
                LOGGER.info(
                    "Closing stale fleet WebSocket client %s after inactivity",
                    client.client_id,
                )
                stop_event.set()
                break

            try:
                message = await asyncio.wait_for(
                    client.queue.get(), timeout=heartbeat_interval
                )
            except asyncio.TimeoutError:
                message = self.build_envelope(
                    "heartbeat",
                    {"connected_clients": self.client_count},
                )

            try:
                await asyncio.wait_for(
                    client.websocket.send_json(message), timeout=send_timeout
                )
                client.last_activity_mono = time.monotonic()
            except Exception as exc:
                LOGGER.debug(
                    "WebSocket send failed for client %s: %s", client.client_id, exc
                )
                stop_event.set()
                break

    async def _receiver_loop(
        self, client: _FleetClient, stop_event: asyncio.Event
    ) -> None:
        """Listen for client heartbeats/messages and detect disconnects."""
        while not stop_event.is_set():
            try:
                msg = await client.websocket.receive()
            except WebSocketDisconnect:
                stop_event.set()
                break
            except Exception:
                stop_event.set()
                break

            if msg.get("type") == "websocket.disconnect":
                stop_event.set()
                break

            client.last_activity_mono = time.monotonic()
            text = msg.get("text")
            if text and text.strip().lower() == "ping":
                pong = self.build_envelope("pong", {"client_id": client.client_id})
                try:
                    await client.websocket.send_json(pong)
                except Exception:
                    stop_event.set()
                    break

    async def handle_client(self, websocket: WebSocket) -> None:
        """Manage the full lifecycle of a single ``/ws/fleet`` WebSocket session."""
        client_id = await self.connect(websocket)
        with self._lock:
            client = self._clients.get(client_id)
        if client is None:  # pragma: no cover
            return

        stop_event = asyncio.Event()
        sender = asyncio.create_task(self._sender_loop(client, stop_event))
        receiver = asyncio.create_task(self._receiver_loop(client, stop_event))
        try:
            _, pending = await asyncio.wait(
                {sender, receiver}, return_when=asyncio.FIRST_COMPLETED
            )
            stop_event.set()
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        finally:
            self.disconnect(client_id)
            try:
                await websocket.close()
            except Exception:
                pass
