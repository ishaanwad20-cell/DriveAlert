"""Non-blocking bidirectional serial client compatible with Module 6 ECGWorker."""

from datetime import datetime, timezone
import logging
import queue
import threading
import time
from typing import Any, List, Optional, Protocol

from src.embedded.config import EmbeddedConfig
from src.embedded.device_protocol import (
    AckPacket,
    ECGSamplePacket,
    HealthTelemetryPacket,
    PacketValidationError,
    decode_packet,
)
from src.embedded.device_status import BatteryStatus, ConnectionState, DeviceHealthStatus
from src.realtime.ecg_worker import ECGAcquisitionError

logger = logging.getLogger(__name__)


class DeviceConnectionError(ECGAcquisitionError):
    """Raised when physical or simulated embedded serial link cannot be opened."""


class BidirectionalSerialTransport(Protocol):
    """Transport abstraction supporting both real pyserial and in-memory simulator."""

    @property
    def is_simulated(self) -> bool: ...
    @property
    def description(self) -> str: ...
    def open(self) -> None: ...
    def close(self) -> None: ...
    def is_open(self) -> bool: ...
    def read_line(self, timeout_sec: float) -> Optional[str]: ...
    def write_line(self, line: str) -> bool: ...


class RealPySerialTransport:
    """Lazy-imported pyserial transport for physical ESP32/USB-UART hardware."""

    def __init__(self, port: Optional[str], baud_rate: int, read_timeout_sec: float) -> None:
        self._port = port
        self._baud_rate = int(baud_rate)
        self._timeout = float(read_timeout_sec)
        self._handle: Optional[Any] = None

    @property
    def is_simulated(self) -> bool:
        return False

    @property
    def description(self) -> str:
        return f"serial:{self._port or 'unconfigured'}@{self._baud_rate}"

    def open(self) -> None:
        if not self._port:
            raise DeviceConnectionError(
                "embedded serial.port is not configured. Confirm board & serial port "
                "(e.g. '/dev/cu.usbserial-...') or set serial.mode='simulator'."
            )
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DeviceConnectionError(
                "pyserial is not installed in .venv; physical embedded serial connection "
                "is unavailable. Install pyserial or use serial.mode='simulator'."
            ) from exc

        try:
            self._handle = serial.Serial(
                port=self._port,
                baudrate=self._baud_rate,
                timeout=self._timeout,
            )
        except Exception as exc:
            self._handle = None
            raise DeviceConnectionError(
                f"Failed to open embedded serial port '{self._port}' at {self._baud_rate}: {exc}"
            ) from exc

    def close(self) -> None:
        if self._handle is not None:
            try:
                self._handle.close()
            except Exception:
                pass
            self._handle = None

    def is_open(self) -> bool:
        return bool(self._handle is not None and getattr(self._handle, "is_open", True))

    def read_line(self, timeout_sec: float) -> Optional[str]:
        if not self.is_open() or self._handle is None:
            raise DeviceConnectionError("Serial port is disconnected.")
        self._handle.timeout = float(timeout_sec)
        raw = self._handle.readline()
        if not raw:
            return None
        return raw.decode("utf-8", errors="ignore").strip()

    def write_line(self, line: str) -> bool:
        if not self.is_open() or self._handle is None:
            return False
        payload = (line.rstrip("\n") + "\n").encode("utf-8")
        self._handle.write(payload)
        self._handle.flush()
        return True


class InMemorySerialTransport:
    """Thread-safe paired queues simulating bidirectional UART between device & host."""

    def __init__(self, name: str = "simulator:uart") -> None:
        self._name = name
        self.device_to_host: "queue.Queue[str]" = queue.Queue(maxsize=4096)
        self.host_to_device: "queue.Queue[str]" = queue.Queue(maxsize=512)
        self._open = False
        self._connected = True
        self._lock = threading.RLock()

    @property
    def is_simulated(self) -> bool:
        return True

    @property
    def description(self) -> str:
        return self._name

    def open(self) -> None:
        with self._lock:
            if not self._connected:
                raise DeviceConnectionError("Simulated serial transport is disconnected.")
            self._open = True

    def close(self) -> None:
        with self._lock:
            self._open = False

    def is_open(self) -> bool:
        with self._lock:
            return self._open and self._connected

    def set_link_connected(self, connected: bool) -> None:
        """Simulate physical USB disconnect / reconnect cleanly."""
        with self._lock:
            self._connected = bool(connected)
            if not connected:
                self._open = False

    def push_from_device(self, line: str) -> bool:
        with self._lock:
            if not self._connected:
                return False
        try:
            self.device_to_host.put_nowait(line)
            return True
        except queue.Full:
            try:
                self.device_to_host.get_nowait()
                self.device_to_host.put_nowait(line)
                return True
            except queue.Empty:
                return False

    def pop_for_device(self, timeout_sec: float = 0.0) -> Optional[str]:
        try:
            return self.host_to_device.get(timeout=max(0.0, timeout_sec))
        except queue.Empty:
            return None

    def read_line(self, timeout_sec: float) -> Optional[str]:
        if not self.is_open():
            raise DeviceConnectionError("Simulated serial transport disconnected.")
        try:
            return self.device_to_host.get(timeout=max(0.0, timeout_sec))
        except queue.Empty:
            if not self.is_open():
                raise DeviceConnectionError("Simulated serial transport disconnected.")
            return None

    def write_line(self, line: str) -> bool:
        if not self.is_open():
            return False
        try:
            self.host_to_device.put_nowait(line.rstrip("\n"))
            return True
        except queue.Full:
            return False


class EmbeddedDeviceClient:
    """Validates inbound packets, tracks sequence gaps/duplicates, and relays commands."""

    def __init__(
        self,
        cfg: EmbeddedConfig,
        transport: BidirectionalSerialTransport,
    ) -> None:
        self.cfg = cfg
        self.transport = transport
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()

        units = "mV" if cfg.ecg_stream.adc_scale_to_mv is not None else "adc_counts"
        dev_id = cfg.simulator.device_id if transport.is_simulated else cfg.ecg_stream.device_id
        self._status = DeviceHealthStatus(
            device_id=dev_id,
            is_simulated=transport.is_simulated,
            connection_state=ConnectionState.DISCONNECTED,
            port_or_transport=transport.description,
            sampling_rate_hz=cfg.ecg_stream.sampling_rate_hz,
            signal_units=units,
        )
        self._last_ecg_seq: Optional[int] = None
        self._host_anchor_mono: Optional[float] = None
        self._dev_anchor_sec: Optional[float] = None

    def open(self) -> None:
        with self._lock:
            self._status.connection_state = ConnectionState.CONNECTING
            try:
                self.transport.open()
            except Exception as exc:
                self._status.connection_state = ConnectionState.ERROR
                self._status.last_error = str(exc)
                raise
            self._status.connection_state = ConnectionState.CONNECTED
            self._status.last_error = None
            self._host_anchor_mono = None
            self._dev_anchor_sec = None

    def close(self) -> None:
        self.transport.close()
        with self._lock:
            self._status.connection_state = ConnectionState.DISCONNECTED

    def send_command_line(self, line: str) -> bool:
        with self._write_lock:
            try:
                return self.transport.write_line(line)
            except Exception as exc:
                logger.warning("Failed sending command to embedded transport: %s", exc)
                return False

    def _map_device_timestamp(self, ts_ms: float, host_now: float) -> float:
        dev_sec = float(ts_ms) / 1000.0
        if self._host_anchor_mono is None or self._dev_anchor_sec is None:
            self._host_anchor_mono = host_now
            self._dev_anchor_sec = dev_sec
            return host_now
        return self._host_anchor_mono + (dev_sec - self._dev_anchor_sec)

    def poll_next_ecg_sample(self, *, timeout_sec: Optional[float] = None) -> Optional[tuple[float, float, bool]]:
        """Read & validate lines until one valid non-duplicate ECG sample is ready or timeout expires.

        Returns (host_monotonic_sec, scaled_ecg_value, lead_off) or None on timeout.
        """
        t_out = (
            float(timeout_sec)
            if timeout_sec is not None
            else float(self.cfg.serial.read_timeout_sec)
        )
        deadline = time.monotonic() + max(0.01, t_out)

        while True:
            rem = max(0.0, deadline - time.monotonic())
            try:
                line = self.transport.read_line(rem)
            except DeviceConnectionError as exc:
                with self._lock:
                    self._status.connection_state = ConnectionState.DISCONNECTED
                    self._status.last_error = str(exc)
                raise
            if line is None:
                return None

            host_now = time.monotonic()
            with self._lock:
                self._status.received_packets += 1
                self._status.last_packet_monotonic_sec = host_now

            try:
                pkt = decode_packet(
                    line,
                    adc_min_valid=self.cfg.ecg_stream.adc_min_valid,
                    adc_max_valid=self.cfg.ecg_stream.adc_max_valid,
                    adc_zero_offset=self.cfg.ecg_stream.adc_zero_offset,
                    adc_scale_to_mv=self.cfg.ecg_stream.adc_scale_to_mv,
                )
            except PacketValidationError as exc:
                with self._lock:
                    self._status.invalid_packets += 1
                    self._status.last_error = str(exc)
                if time.monotonic() >= deadline:
                    return None
                continue

            if isinstance(pkt, ECGSamplePacket):
                with self._lock:
                    if self._last_ecg_seq is not None:
                        if pkt.seq <= self._last_ecg_seq:
                            self._status.duplicate_packets += 1
                            if time.monotonic() >= deadline:
                                return None
                            continue
                        if pkt.seq > self._last_ecg_seq + 1:
                            self._status.sequence_gaps += pkt.seq - self._last_ecg_seq - 1
                    self._last_ecg_seq = pkt.seq
                    self._status.valid_ecg_packets += 1
                    self._status.lead_off_active = bool(pkt.lead_off)
                    self._status.device_id = pkt.device_id
                    ts_mono = self._map_device_timestamp(pkt.timestamp_ms, host_now)
                return ts_mono, pkt.scaled_value, pkt.lead_off

            if isinstance(pkt, HealthTelemetryPacket):
                with self._lock:
                    self._status.device_id = pkt.device_id
                    self._status.uptime_ms = pkt.uptime_ms
                    self._status.lead_off_active = bool(pkt.lead_off)
                    self._status.last_heartbeat_iso = datetime.now(timezone.utc).isoformat()
                    self._status.battery = BatteryStatus(
                        supported=pkt.battery_supported,
                        voltage_v=pkt.battery_v,
                        percent=pkt.battery_pct,
                        charging=pkt.charging,
                    )
            elif isinstance(pkt, AckPacket):
                with self._lock:
                    self._status.last_heartbeat_iso = datetime.now(timezone.utc).isoformat()

            if time.monotonic() >= deadline:
                return None

    def get_status(self) -> DeviceHealthStatus:
        """Return thread-safe snapshot of connection & packet telemetry."""
        with self._lock:
            return DeviceHealthStatus(
                device_id=self._status.device_id,
                is_simulated=self._status.is_simulated,
                connection_state=self._status.connection_state,
                port_or_transport=self._status.port_or_transport,
                sampling_rate_hz=self._status.sampling_rate_hz,
                signal_units=self._status.signal_units,
                uptime_ms=self._status.uptime_ms,
                last_heartbeat_iso=self._status.last_heartbeat_iso,
                last_packet_monotonic_sec=self._status.last_packet_monotonic_sec,
                received_packets=self._status.received_packets,
                valid_ecg_packets=self._status.valid_ecg_packets,
                invalid_packets=self._status.invalid_packets,
                duplicate_packets=self._status.duplicate_packets,
                sequence_gaps=self._status.sequence_gaps,
                lead_off_active=self._status.lead_off_active,
                battery=BatteryStatus(
                    supported=self._status.battery.supported,
                    voltage_v=self._status.battery.voltage_v,
                    percent=self._status.battery.percent,
                    charging=self._status.battery.charging,
                ),
                actuators=self._status.actuators,
                last_error=self._status.last_error,
            )
