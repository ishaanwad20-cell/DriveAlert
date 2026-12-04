"""Loopback-only authenticated WebSocket server receiving local browser camera frames."""

from __future__ import annotations

import asyncio
from http import HTTPStatus
import json
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional
import uuid

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from src.local_bridge.config import LocalBridgeConfig
from src.local_bridge.frame_queue import BoundedCameraFrameQueue
from src.local_bridge.protocol import (
    FrameValidationError,
    decode_camera_frame_packet,
)
from src.local_bridge.security import EphemeralPairingManager


logger = logging.getLogger(__name__)

StatusProvider = Callable[[], Dict[str, Any]]


class LocalCameraBridgeServer:
    """Strictly loopback WebSocket server receiving JPEG frames from one paired browser."""

    def __init__(
        self,
        cfg: LocalBridgeConfig,
        frame_queue: BoundedCameraFrameQueue,
        pairing: Optional[EphemeralPairingManager] = None,
        status_provider: Optional[StatusProvider] = None,
    ) -> None:
        cfg.validate()
        self.cfg = cfg
        self.frame_queue = frame_queue
        self.pairing = pairing or EphemeralPairingManager(
            token_ttl_sec=cfg.pairing.token_ttl_sec
        )
        self._status_provider = status_provider

        self._lock = threading.Lock()
        self._active_client: Optional[ServerConnection] = None
        self._active_bridge_session_id: Optional[str] = None
        self._bound_port: Optional[int] = None

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server: Optional[Server] = None
        self._thread: Optional[threading.Thread] = None
        self._ready_event = threading.Event()
        self._startup_error: Optional[BaseException] = None
        self._stop_async_event: Optional[asyncio.Event] = None

    @property
    def is_client_connected(self) -> bool:
        with self._lock:
            return self._active_client is not None

    @property
    def bound_port(self) -> int:
        return self._bound_port or self.cfg.server.port

    def set_status_provider(self, provider: StatusProvider) -> None:
        self._status_provider = provider

    def _process_request(
        self, connection: ServerConnection, request: Request
    ) -> Optional[Response]:
        # Enforce configured WebSocket path strictly (strip any query parameters for path check)
        raw_path = request.path.split("?", 1)[0]
        if raw_path != self.cfg.server.path:
            return connection.respond(HTTPStatus.NOT_FOUND, "Not Found\n")

        # Defense-in-depth Origin validation in addition to serve(origins=...)
        origin = request.headers.get("Origin")
        if not origin or origin not in self.cfg.server.allowed_origins:
            return connection.respond(
                HTTPStatus.FORBIDDEN, "Disallowed browser Origin\n"
            )
        return None

    async def _send_json(self, ws: ServerConnection, payload: Dict[str, Any]) -> None:
        await ws.send(json.dumps(payload))

    async def _status_emitter_loop(
        self, ws: ServerConnection, stop_flag: asyncio.Event
    ) -> None:
        while not stop_flag.is_set():
            try:
                await asyncio.sleep(0.5)
                if stop_flag.is_set():
                    break
                payload: Dict[str, Any] = {
                    "type": "status",
                    "bridge_connected": True,
                    **self.frame_queue.snapshot_metrics(),
                }
                if self._status_provider is not None:
                    payload.update(self._status_provider())
                await self._send_json(ws, payload)
            except ConnectionClosed:
                break
            except Exception as exc:
                logger.debug("Bridge status emitter exited cleanly: %s", exc)
                break

    async def _handle_connection(self, ws: ServerConnection) -> None:
        bridge_session_id: Optional[str] = None
        claimed_slot = False
        status_task: Optional[asyncio.Task[None]] = None
        stop_flag = asyncio.Event()

        try:
            # 1. Authenticate first via control message (never URL query params)
            try:
                raw_auth = await asyncio.wait_for(
                    ws.recv(), timeout=self.cfg.server.auth_timeout_sec
                )
            except asyncio.TimeoutError:
                await ws.close(code=1008, reason="Pairing timeout")
                return

            if not isinstance(raw_auth, str):
                await ws.close(code=1008, reason="JSON pairing message required")
                return

            try:
                auth_msg = json.loads(raw_auth)
            except json.JSONDecodeError:
                await ws.close(code=1008, reason="Malformed pairing JSON")
                return

            if (
                not isinstance(auth_msg, dict)
                or auth_msg.get("type") != "pair"
                or not self.pairing.verify_token(auth_msg.get("token"))
            ):
                logger.warning("Rejected unauthenticated local bridge pairing attempt")
                await self._send_json(
                    ws,
                    {
                        "type": "error",
                        "code": "PAIRING_FAILED",
                        "message": "Invalid or expired local pairing token",
                    },
                )
                await ws.close(code=1008, reason="Invalid or expired pairing token")
                return

            # 2. Enforce strict single active driver stream (max_connections == 1)
            with self._lock:
                if self._active_client is not None:
                    await self._send_json(
                        ws,
                        {
                            "type": "error",
                            "code": "STREAM_BUSY",
                            "message": "Another local driver camera stream is already active",
                        },
                    )
                    await ws.close(
                        code=1008, reason="Single driver camera session already active"
                    )
                    return
                bridge_session_id = f"lbr_{uuid.uuid4().hex[:10]}"
                self._active_client = ws
                self._active_bridge_session_id = bridge_session_id
                claimed_slot = True

            self.frame_queue.reset_stream_sequence()
            await self._send_json(
                ws,
                {
                    "type": "paired",
                    "bridge_session_id": bridge_session_id,
                    "max_width": self.cfg.stream.max_width,
                    "max_height": self.cfg.stream.max_height,
                    "target_fps": self.cfg.stream.target_fps,
                    "max_payload_bytes": self.cfg.stream.max_payload_bytes,
                },
            )
            logger.info("Paired local camera bridge session %s", bridge_session_id)

            status_task = asyncio.create_task(
                self._status_emitter_loop(ws, stop_flag)
            )

            # 3. Stream validated binary JPEG packets until stop, timeout, or disconnect
            while True:
                try:
                    incoming = await asyncio.wait_for(
                        ws.recv(), timeout=self.cfg.server.inactivity_timeout_sec
                    )
                except asyncio.TimeoutError:
                    await self._send_json(
                        ws,
                        {
                            "type": "error",
                            "code": "INACTIVITY_TIMEOUT",
                            "message": "Camera stream closed due to inactivity",
                        },
                    )
                    await ws.close(code=1001, reason="Inactivity timeout")
                    break

                if isinstance(incoming, str):
                    try:
                        ctrl = json.loads(incoming)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(ctrl, dict) and ctrl.get("type") == "stop":
                        await ws.close(code=1000, reason="Stopped by driver")
                        break
                    continue

                if not isinstance(incoming, (bytes, bytearray)):
                    self.frame_queue.record_invalid_frame()
                    continue

                try:
                    decoded = decode_camera_frame_packet(
                        bytes(incoming),
                        max_payload_bytes=self.cfg.stream.max_payload_bytes,
                        max_width=self.cfg.stream.max_width,
                        max_height=self.cfg.stream.max_height,
                    )
                except FrameValidationError as exc:
                    self.frame_queue.record_invalid_frame()
                    await self._send_json(
                        ws,
                        {
                            "type": "warning",
                            "code": "INVALID_FRAME",
                            "message": str(exc),
                        },
                    )
                    continue

                self.frame_queue.push(decoded)

        except ConnectionClosed:
            pass
        finally:
            stop_flag.set()
            if status_task is not None:
                status_task.cancel()
                await asyncio.gather(status_task, return_exceptions=True)

            if claimed_slot:
                with self._lock:
                    if self._active_client is ws:
                        self._active_client = None
                        self._active_bridge_session_id = None
                self.frame_queue.reset_stream_sequence()
                logger.info(
                    "Local camera bridge session %s disconnected cleanly",
                    bridge_session_id,
                )

    async def _run_async(self) -> None:
        self._stop_async_event = asyncio.Event()
        try:
            async with serve(
                self._handle_connection,
                self.cfg.server.host,
                self.cfg.server.port,
                origins=self.cfg.server.allowed_origins,
                process_request=self._process_request,
                max_size=self.cfg.stream.max_payload_bytes + 64,
                ping_interval=15.0,
                ping_timeout=15.0,
            ) as server:
                self._server = server
                if server.sockets:
                    self._bound_port = int(server.sockets[0].getsockname()[1])
                self._ready_event.set()
                await self._stop_async_event.wait()
        except BaseException as exc:
            self._startup_error = exc
            self._ready_event.set()
            raise
        finally:
            self._server = None

    def start(self, wait_timeout_sec: float = 5.0) -> None:
        """Start the loopback WebSocket bridge server in a dedicated daemon thread."""
        if self._thread is not None and self._thread.is_alive():
            return

        self._ready_event.clear()
        self._startup_error = None

        def _thread_entry() -> None:
            loop = asyncio.new_event_loop()
            self._loop = loop
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self._run_async())
            finally:
                loop.close()
                self._loop = None

        self._thread = threading.Thread(
            target=_thread_entry,
            name="DriveAlert-LocalCameraBridge",
            daemon=True,
        )
        self._thread.start()

        if not self._ready_event.wait(timeout=wait_timeout_sec):
            raise TimeoutError("Local camera bridge server failed to bind in time")
        if self._startup_error is not None:
            raise RuntimeError(
                f"Local camera bridge startup failed: {self._startup_error}"
            )

    def stop(self, timeout_sec: float = 3.0) -> None:
        """Close active client connection and stop WebSocket server cleanly."""
        loop = self._loop
        stop_ev = self._stop_async_event
        if loop is not None and stop_ev is not None and not loop.is_closed():
            loop.call_soon_threadsafe(stop_ev.set)

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_sec)
        self._thread = None
