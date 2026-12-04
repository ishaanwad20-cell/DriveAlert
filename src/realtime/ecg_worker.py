"""Thread-safe live serial ECG adapter, replay adapter, and acquisition worker."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any, List, Optional, Protocol, Tuple

import numpy as np

from src.ecg.loader import ECGRecording, load_csv_ecg, load_edf_ecg
from src.realtime.buffers import ECGRollingBuffer
from src.realtime.config import ECGRealtimeConfig, ReplayRealtimeConfig, SerialECGAdapterConfig
from src.realtime.types import ECGSampleBlock, SensorHealthStatus, StreamStatus

logger = logging.getLogger(__name__)


class ECGAcquisitionError(RuntimeError):
    """Raised when the configured ECG input device cannot be opened or read."""


class ECGInputAdapter(Protocol):
    """Common interface for live serial ECG streams and recorded ECG replay."""

    def open(self) -> None: ...
    def read_block(self) -> ECGSampleBlock: ...
    def close(self) -> None: ...


def compute_block_quality_flags(
    values: np.ndarray,
    *,
    sat_min: Optional[float] = None,
    sat_max: Optional[float] = None,
    flatline_std_epsilon: float = 1e-6,
) -> Tuple[np.ndarray, float, bool]:
    """Detect ADC rail clipping/saturation and flatline segments inside a voltage block."""
    arr = np.asarray(values, dtype=np.float64)
    sat_mask = np.zeros(arr.size, dtype=bool)
    if sat_min is not None:
        sat_mask |= arr <= float(sat_min)
    if sat_max is not None:
        sat_mask |= arr >= float(sat_max)
    sat_frac = float(np.mean(sat_mask)) if arr.size > 0 else 0.0
    finite = arr[np.isfinite(arr)]
    flatline = bool(finite.size >= 4 and float(np.std(finite)) <= flatline_std_epsilon)
    return sat_mask, sat_frac, flatline


class SerialECGAdapter:
    """Configurable serial ECG input adapter (requires hardware & pyserial at runtime)."""

    def __init__(
        self,
        serial_cfg: SerialECGAdapterConfig,
        *,
        sampling_rate_hz: float = 512.0,
        chunk_size_samples: int = 64,
    ) -> None:
        self.serial_cfg = serial_cfg
        self.sampling_rate_hz = float(sampling_rate_hz)
        self.chunk_size_samples = max(1, int(chunk_size_samples))
        self._serial_handle: Optional[Any] = None
        self._host_anchor: Optional[float] = None
        self._dev_anchor_sec: Optional[float] = None

    def open(self) -> None:
        if not self.serial_cfg.port:
            raise ECGAcquisitionError(
                "ecg.serial.port is not configured. Specify an explicit serial device path "
                "(e.g. '/dev/cu.usbserial-...') or set ecg.source_mode='replay'."
            )
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ECGAcquisitionError(
                "pyserial is not installed in the Python environment; physical serial ECG "
                "acquisition is unavailable. Install pyserial when connecting hardware, or use "
                "ecg.source_mode='replay'."
            ) from exc

        try:
            self._serial_handle = serial.Serial(
                port=self.serial_cfg.port,
                baudrate=int(self.serial_cfg.baud_rate),
                timeout=float(self.serial_cfg.read_timeout_sec),
            )
            self._host_anchor = None
            self._dev_anchor_sec = None
        except Exception as exc:
            self._serial_handle = None
            raise ECGAcquisitionError(
                f"Failed to open ECG serial port '{self.serial_cfg.port}' "
                f"at {self.serial_cfg.baud_rate} baud: {exc}"
            ) from exc

    def _parse_line(self, line: str, host_now: float) -> Optional[Tuple[float, float]]:
        """Parse one decoded serial packet line into (monotonic_sec, raw_ecg_value)."""
        fmt = self.serial_cfg.packet_format
        text = line.strip()
        if not text:
            return None

        if fmt == "value_per_line":
            return host_now, float(text)

        if fmt == "timestamp_value_csv":
            parts = [p.strip() for p in text.split(",")]
            if len(parts) < 2:
                return None
            raw_t = float(parts[0])
            val_idx = int(self.serial_cfg.channel) if self.serial_cfg.channel.isdigit() else 1
            val = float(parts[val_idx])
            return self._resolve_device_timestamp(raw_t, host_now), val

        if fmt == "json_line":
            obj = json.loads(text)
            ch = self.serial_cfg.channel
            if ch not in obj:
                return None
            val = float(obj[ch])
            if self.serial_cfg.timestamp_unit == "host" or "timestamp" not in obj:
                ts = host_now
            else:
                ts = self._resolve_device_timestamp(float(obj["timestamp"]), host_now)
            return ts, val

        raise ValueError(f"Unsupported serial packet_format: {fmt}")

    def _resolve_device_timestamp(self, raw_t: float, host_now: float) -> float:
        unit = self.serial_cfg.timestamp_unit
        if unit == "host":
            return host_now
        dev_sec = raw_t / 1000.0 if unit == "ms" else raw_t
        if self._host_anchor is None or self._dev_anchor_sec is None:
            self._host_anchor = host_now
            self._dev_anchor_sec = dev_sec
            return host_now
        return self._host_anchor + (dev_sec - self._dev_anchor_sec)

    def read_block(self) -> ECGSampleBlock:
        if self._serial_handle is None:
            raise ECGAcquisitionError("SerialECGAdapter is not open.")

        ts_list: List[float] = []
        val_list: List[float] = []
        while len(val_list) < self.chunk_size_samples:
            raw = self._serial_handle.readline()
            if not raw:
                if val_list:
                    break
                raise TimeoutError("Timed out waiting for serial ECG packet.")
            host_now = time.monotonic()
            decoded = raw.decode("utf-8", errors="ignore")
            try:
                parsed = self._parse_line(decoded, host_now)
            except (ValueError, KeyError, json.JSONDecodeError):
                continue
            if parsed is not None:
                ts_list.append(parsed[0])
                val_list.append(parsed[1])

        if not val_list:
            raise TimeoutError("No valid ECG packets parsed from serial stream.")

        ts_arr = np.asarray(ts_list, dtype=np.float64)
        val_arr = np.asarray(val_list, dtype=np.float64)
        _, sat_frac, flatline = compute_block_quality_flags(
            val_arr,
            sat_min=self.serial_cfg.adc_saturation_min,
            sat_max=self.serial_cfg.adc_saturation_max,
            flatline_std_epsilon=self.serial_cfg.flatline_std_epsilon,
        )
        return ECGSampleBlock(
            timestamps_monotonic_sec=ts_arr,
            values=val_arr,
            wall_time_iso=datetime.now(timezone.utc).isoformat(),
            sampling_rate_hz_nominal=self.sampling_rate_hz,
            saturated_fraction=sat_frac,
            flatline_flag=flatline,
            source_name=f"serial:{self.serial_cfg.port}",
        )

    def close(self) -> None:
        if self._serial_handle is not None:
            try:
                self._serial_handle.close()
            except Exception:
                pass
            self._serial_handle = None


class ReplayECGAdapter:
    """Deterministic ECG sample replay adapter reading EDF, CSV, or an in-memory recording."""

    def __init__(
        self,
        *,
        replay_cfg: Optional[ReplayRealtimeConfig] = None,
        recording: Optional[ECGRecording] = None,
        channel_aliases: Optional[List[str]] = None,
        chunk_size_samples: int = 64,
        base_monotonic_sec: Optional[float] = None,
    ) -> None:
        self.replay_cfg = replay_cfg or ReplayRealtimeConfig()
        self._provided_recording = recording
        self.channel_aliases = channel_aliases or ["ECG", "EKG", "ECG1", "ECG2"]
        self.chunk_size_samples = max(1, int(chunk_size_samples))
        self.base_monotonic_sec = base_monotonic_sec

        self._recording: Optional[ECGRecording] = None
        self._cursor: int = 0
        self._loop_offset_sec: float = 0.0
        self._anchor_mono: float = 0.0
        self._last_emitted_rel_sec: float = 0.0

    def open(self) -> None:
        if self._provided_recording is not None:
            rec = self._provided_recording
        elif self.replay_cfg.ecg_path:
            path = Path(self.replay_cfg.ecg_path)
            if not path.exists():
                raise ECGAcquisitionError(f"Replay ECG file not found: {path}")
            suffix = path.suffix.lower()
            if suffix == ".edf":
                rec = load_edf_ecg(
                    path,
                    channel_aliases=self.channel_aliases,
                    channel_name=self.replay_cfg.ecg_channel_name,
                )
            elif suffix == ".csv":
                rec = load_csv_ecg(
                    path,
                    value_column=self.replay_cfg.ecg_csv_value_column,
                    sampling_rate_hz=None,
                    time_column=self.replay_cfg.ecg_csv_time_column,
                )
            else:
                raise ECGAcquisitionError(f"Unsupported replay ECG format '{suffix}'; use .edf or .csv.")
        else:
            raise ECGAcquisitionError(
                "ecg.source_mode='replay' requires replay.ecg_path or an in-memory ECGRecording."
            )

        self._recording = rec
        self._cursor = 0
        self._loop_offset_sec = 0.0
        self._anchor_mono = (
            time.monotonic()
            if self.base_monotonic_sec is None
            else float(self.base_monotonic_sec)
        )
        self._last_emitted_rel_sec = 0.0

    def read_block(self) -> ECGSampleBlock:
        if self._recording is None:
            raise ECGAcquisitionError("ReplayECGAdapter is not open.")
        rec = self._recording
        n_total = rec.signal.size

        if self._cursor >= n_total:
            if not self.replay_cfg.loop:
                raise EOFError("End of ECG replay recording reached.")
            self._loop_offset_sec += n_total / rec.sampling_rate_hz
            self._cursor = 0

        end = min(n_total, self._cursor + self.chunk_size_samples)
        idx = np.arange(self._cursor, end, dtype=np.float64)
        rel_times = self._loop_offset_sec + idx / float(rec.sampling_rate_hz)
        ts_arr = self._anchor_mono + rel_times
        val_arr = rec.signal[self._cursor : end].astype(np.float64, copy=True)
        self._cursor = end

        speed = float(self.replay_cfg.playback_speed)
        if speed > 0.0:
            target_mono = self._anchor_mono + (float(rel_times[-1]) / speed)
            now = time.monotonic()
            if target_mono > now:
                time.sleep(min(target_mono - now, 1.0))

        _, sat_frac, flatline = compute_block_quality_flags(val_arr)
        return ECGSampleBlock(
            timestamps_monotonic_sec=ts_arr,
            values=val_arr,
            wall_time_iso=datetime.now(timezone.utc).isoformat(),
            sampling_rate_hz_nominal=float(rec.sampling_rate_hz),
            saturated_fraction=sat_frac,
            flatline_flag=flatline,
            source_name=f"replay:{Path(rec.source_path).name}",
        )

    def close(self) -> None:
        self._recording = None


class ECGWorker:
    """Acquires live/replayed ECG chunks in a background thread into ECGRollingBuffer."""

    def __init__(
        self,
        ecg_cfg: ECGRealtimeConfig,
        buffer: Optional[ECGRollingBuffer] = None,
        *,
        replay_cfg: Optional[ReplayRealtimeConfig] = None,
        adapter: Optional[ECGInputAdapter] = None,
        channel_aliases: Optional[List[str]] = None,
    ) -> None:
        self.ecg_cfg = ecg_cfg
        self.replay_cfg = replay_cfg or ReplayRealtimeConfig()
        self.buffer = buffer or ECGRollingBuffer()
        self._external_adapter = adapter
        self.channel_aliases = channel_aliases or ["ECG", "EKG", "ECG1", "ECG2"]

        self._adapter: Optional[ECGInputAdapter] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._status_lock = threading.RLock()
        self._status = StreamStatus(
            enabled=ecg_cfg.enabled,
            connected=False,
            health=SensorHealthStatus.UNAVAILABLE,
        )
        self._sample_counter: int = 0
        self.nominal_fs_hz: float = float(ecg_cfg.sampling_rate_hz)

    def _build_adapter(self) -> ECGInputAdapter:
        if self._external_adapter is not None:
            return self._external_adapter
        if self.ecg_cfg.source_mode == "serial":
            return SerialECGAdapter(
                self.ecg_cfg.serial,
                sampling_rate_hz=self.ecg_cfg.sampling_rate_hz,
                chunk_size_samples=self.ecg_cfg.chunk_size_samples,
            )
        return ReplayECGAdapter(
            replay_cfg=self.replay_cfg,
            channel_aliases=self.channel_aliases,
            chunk_size_samples=self.ecg_cfg.chunk_size_samples,
        )

    def push_block(self, block: ECGSampleBlock) -> int:
        """Push one ECGSampleBlock into ECGRollingBuffer and update stream telemetry."""
        sat_mask, _, flatline = compute_block_quality_flags(
            block.values,
            sat_min=self.ecg_cfg.serial.adc_saturation_min,
            sat_max=self.ecg_cfg.serial.adc_saturation_max,
            flatline_std_epsilon=self.ecg_cfg.serial.flatline_std_epsilon,
        )
        is_flat = bool(block.flatline_flag or flatline)
        accepted = self.buffer.append_block(
            block.timestamps_monotonic_sec,
            block.values,
            saturated_mask=sat_mask,
            flatline_flag=is_flat,
        )
        if accepted > 0:
            self._sample_counter += accepted
            self.nominal_fs_hz = float(block.sampling_rate_hz_nominal)
            stats = self.buffer.snapshot_stats()
            measured_fs = float(stats["measured_fs_hz"] or block.sampling_rate_hz_nominal)
            health = (
                SensorHealthStatus.DEGRADED
                if (is_flat or block.saturated_fraction > 0.1)
                else SensorHealthStatus.GOOD
            )
            with self._status_lock:
                self._status.connected = True
                self._status.health = health
                self._status.last_monotonic_sec = float(block.timestamps_monotonic_sec[-1])
                self._status.last_wall_time_iso = block.wall_time_iso
                self._status.sample_or_frame_count = self._sample_counter
                self._status.measured_rate_hz = measured_fs
                self._status.last_error = None
        return accepted

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._adapter is None:
                    adp = self._build_adapter()
                    adp.open()
                    self._adapter = adp
                    with self._status_lock:
                        self._status.connected = True
                        self._status.last_error = None

                block = self._adapter.read_block()
                self.push_block(block)
            except EOFError:
                logger.info("ECG replay completed (EOF).")
                with self._status_lock:
                    self._status.connected = False
                    self._status.health = SensorHealthStatus.UNAVAILABLE
                    self._status.last_error = "Replay ECG completed (EOF)"
                self._close_adapter()
                break
            except TimeoutError:
                with self._status_lock:
                    self._status.health = SensorHealthStatus.DEGRADED
                    self._status.last_error = "ECG packet read timeout"
                continue
            except Exception as exc:
                with self._status_lock:
                    self._status.connected = False
                    self._status.health = SensorHealthStatus.UNAVAILABLE
                    self._status.last_error = str(exc)
                logger.warning("ECG acquisition error: %s", exc)
                self._close_adapter()
                if self._stop_event.wait(self.ecg_cfg.serial.reconnect_interval_sec):
                    break

        self._close_adapter()

    def _close_adapter(self) -> None:
        if self._adapter is not None:
            try:
                self._adapter.close()
            except Exception:
                pass
            self._adapter = None

    def start(self) -> None:
        """Start background ECG thread (no-op if disabled)."""
        if not self.ecg_cfg.enabled:
            with self._status_lock:
                self._status.enabled = False
                self._status.connected = False
                self._status.health = SensorHealthStatus.UNAVAILABLE
                self._status.last_error = "ECG disabled by configuration"
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="DriveAlert-ECGWorker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout_sec: float = 3.0) -> None:
        """Signal ECG worker shutdown cleanly and release adapter."""
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_sec)
        self._close_adapter()

    def get_status(self) -> StreamStatus:
        """Return a thread-safe snapshot of ECG stream connectivity and health."""
        with self._status_lock:
            return StreamStatus(
                enabled=self._status.enabled,
                connected=self._status.connected,
                health=self._status.health,
                last_monotonic_sec=self._status.last_monotonic_sec,
                last_wall_time_iso=self._status.last_wall_time_iso,
                sample_or_frame_count=self._status.sample_or_frame_count,
                measured_rate_hz=self._status.measured_rate_hz,
                last_error=self._status.last_error,
            )
