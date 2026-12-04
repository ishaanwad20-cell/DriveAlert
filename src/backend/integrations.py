"""Non-blocking adapters bridging Module 6, Module 7, and Module 8 to Module 9.

This module sits cleanly outside Modules 2-8 without modifying any upstream
packages. It converts Module 7 ``DecisionEvent`` instances and Module 8
``DeviceHealthStatus`` snapshots into validated backend API payloads and
delivers them asynchronously via a bounded background queue so real-time
camera, ECG, and decision threads are never blocked by HTTP I/O.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Any, Callable, Dict, Optional, Union

import httpx

from src.decision.engine import FatigueDecisionEngine
from src.decision.types import DecisionEvent
from src.embedded.device_status import ConnectionState, DeviceHealthStatus


LOGGER = logging.getLogger(__name__)

_CONNECTION_STATE_MAP = {
    ConnectionState.CONNECTED.value: "CONNECTED",
    ConnectionState.DISCONNECTED.value: "DISCONNECTED",
    ConnectionState.RECONNECTING.value: "RECONNECTING",
    ConnectionState.CONNECTING.value: "RECONNECTING",
    ConnectionState.ERROR.value: "ERROR",
}


def decision_event_to_ingest_payload(
    event: Union[DecisionEvent, Dict[str, Any]],
    *,
    driver_id: Optional[str] = None,
    device_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Convert a Module 7 ``DecisionEvent`` (or its ``to_dict()``) to API JSON."""
    raw = event.to_dict() if isinstance(event, DecisionEvent) else dict(event)
    payload: Dict[str, Any] = {
        "event_id": raw["event_id"],
        "session_id": raw["session_id"],
        "driver_id": driver_id,
        "device_id": device_id,
        "timestamp": raw["timestamp"],
        "monotonic_sec": raw.get("monotonic_sec"),
        "window_id": raw.get("window_id"),
        "window_index": raw.get("window_index"),
        "decision_state": raw["decision_state"],
        "alert_level": raw["alert_level"],
        "explanation": raw.get("explanation", ""),
        "contributing_modalities": list(raw.get("contributing_modalities") or []),
        "signal_quality": dict(raw.get("signal_quality") or {}),
        "model_outputs": dict(raw.get("model_outputs") or {}),
        "acknowledgement_status": raw.get(
            "acknowledgement_status", "UNACKNOWLEDGED"
        ),
    }

    active_alert = raw.get("active_alert")
    if isinstance(active_alert, dict):
        payload["active_alert"] = {
            "alert_id": active_alert.get("alert_id"),
            "level": active_alert.get("level"),
            "decision_state": active_alert.get("decision_state"),
            "reason": active_alert.get("reason"),
            "acknowledgement_status": active_alert.get("acknowledgement_status"),
        }
    return payload


def device_health_to_register_payload(
    health: DeviceHealthStatus,
    *,
    assigned_driver_id: Optional[str] = None,
    firmware_version: str = "0.8.0",
) -> Dict[str, Any]:
    """Convert a Module 8 ``DeviceHealthStatus`` to ``POST /api/devices/register``."""
    conn_val = _CONNECTION_STATE_MAP.get(
        health.connection_state.value, "DISCONNECTED"
    )
    device_type = "SIMULATED" if health.is_simulated else "ESP32"
    return {
        "device_id": health.device_id,
        "device_type": device_type,
        "firmware_version": firmware_version,
        "transport": health.port_or_transport,
        "assigned_driver_id": assigned_driver_id,
        "connection_status": conn_val,
        "is_simulated": health.is_simulated,
        "lead_off_active": health.lead_off_active,
        "battery_percent": health.battery.percent,
        "battery_voltage": health.battery.voltage_v,
        "metadata_json": {
            "sampling_rate_hz": health.sampling_rate_hz,
            "signal_units": health.signal_units,
            "received_packets": health.received_packets,
            "valid_ecg_packets": health.valid_ecg_packets,
            "invalid_packets": health.invalid_packets,
            "sequence_gaps": health.sequence_gaps,
        },
    }


def device_health_to_heartbeat_payload(
    health: DeviceHealthStatus,
) -> Dict[str, Any]:
    """Convert a Module 8 ``DeviceHealthStatus`` to ``POST /api/devices/{id}/heartbeat``."""
    conn_val = _CONNECTION_STATE_MAP.get(
        health.connection_state.value, "DISCONNECTED"
    )
    return {
        "connection_status": conn_val,
        "lead_off_active": health.lead_off_active,
        "battery_percent": health.battery.percent,
        "battery_voltage": health.battery.voltage_v,
        "transport": health.port_or_transport,
        "is_simulated": health.is_simulated,
        "last_seen": health.last_heartbeat_iso,
        "metadata_json": {
            "received_packets": health.received_packets,
            "valid_ecg_packets": health.valid_ecg_packets,
            "invalid_packets": health.invalid_packets,
            "duplicate_packets": health.duplicate_packets,
            "sequence_gaps": health.sequence_gaps,
            "last_error": health.last_error,
        },
    }


class BackendHTTPClient:
    """HTTP transport client supporting remote URLs or injected ASGI clients."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        client: Optional[Any] = None,
        timeout_sec: float = 5.0,
    ) -> None:
        self._owns_client = client is None
        self._client = (
            client
            if client is not None
            else httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_sec)
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def create_driver(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._client.post("/api/drivers", json=payload)
        resp.raise_for_status()
        return resp.json()

    def register_device(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._client.post("/api/devices/register", json=payload)
        resp.raise_for_status()
        return resp.json()

    def send_heartbeat(
        self, device_id: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        resp = self._client.post(
            f"/api/devices/{device_id}/heartbeat", json=payload
        )
        resp.raise_for_status()
        return resp.json()

    def start_session(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._client.post("/api/sessions/start", json=payload)
        resp.raise_for_status()
        return resp.json()

    def end_session(
        self, session_id: str, payload: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        resp = self._client.post(
            f"/api/sessions/{session_id}/end", json=payload or {}
        )
        resp.raise_for_status()
        return resp.json()

    def post_monitoring_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._client.post("/api/monitoring/events", json=payload)
        resp.raise_for_status()
        return resp.json()


class BackendTelemetryPublisher:
    """Asynchronous bounded-queue publisher for Module 6/7/8 runtime pipelines.

    Drops oldest queued telemetry only if the bounded buffer fills up during
    prolonged backend outage, guaranteeing real-time loops remain unaffected.
    """

    def __init__(
        self,
        client: BackendHTTPClient,
        *,
        max_queue_size: int = 256,
        drop_oldest_on_full: bool = True,
    ) -> None:
        self._client = client
        self._queue: queue.Queue[Optional[tuple[str, str, Dict[str, Any]]]] = (
            queue.Queue(maxsize=max_queue_size)
        )
        self._drop_oldest = drop_oldest_on_full
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self.sent_count = 0
        self.failed_count = 0

    def start(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._stop_event.clear()
        self._worker = threading.Thread(
            target=self._run_loop, name="drivealert-backend-pub", daemon=True
        )
        self._worker.start()

    def stop(self, drain_timeout_sec: float = 2.0) -> None:
        if self._worker is None:
            return
        self.flush(timeout_sec=drain_timeout_sec)
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        self._worker.join(timeout=drain_timeout_sec)
        self._worker = None

    def flush(self, timeout_sec: float = 3.0) -> bool:
        """Wait until all currently queued items have been attempted."""
        deadline = time.monotonic() + timeout_sec
        while not self._queue.empty() and time.monotonic() < deadline:
            time.sleep(0.01)
        return self._queue.empty()

    def _enqueue(self, kind: str, target_id: str, payload: Dict[str, Any]) -> None:
        item = (kind, target_id, payload)
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            if self._drop_oldest:
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except queue.Empty:
                    pass
                try:
                    self._queue.put_nowait(item)
                except queue.Full:
                    pass

    def enqueue_decision_event(
        self,
        event: Union[DecisionEvent, Dict[str, Any]],
        *,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
    ) -> None:
        """Queue a Module 7 DecisionEvent for non-blocking delivery."""
        payload = decision_event_to_ingest_payload(
            event, driver_id=driver_id, device_id=device_id
        )
        self._enqueue("event", payload["event_id"], payload)

    def enqueue_device_status(self, health: DeviceHealthStatus) -> None:
        """Queue a Module 8 DeviceHealthStatus heartbeat for non-blocking delivery."""
        payload = device_health_to_heartbeat_payload(health)
        self._enqueue("heartbeat", health.device_id, payload)

    def attach_decision_engine(
        self,
        engine: FatigueDecisionEngine,
        *,
        driver_id: Optional[str] = None,
        device_id: Optional[str] = None,
    ) -> Callable[[DecisionEvent], None]:
        """Attach directly to a Module 7 ``FatigueDecisionEngine`` via callback."""

        def _callback(event: DecisionEvent) -> None:
            self.enqueue_decision_event(
                event, driver_id=driver_id, device_id=device_id
            )

        engine.register_callback(_callback)
        return _callback

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if item is None:
                self._queue.task_done()
                break

            kind, target_id, payload = item
            try:
                if kind == "event":
                    self._client.post_monitoring_event(payload)
                elif kind == "heartbeat":
                    self._client.send_heartbeat(target_id, payload)
                self.sent_count += 1
            except Exception as exc:
                self.failed_count += 1
                LOGGER.warning(
                    "Backend telemetry send failed (%s:%s): %s",
                    kind,
                    target_id,
                    exc,
                )
            finally:
                self._queue.task_done()
