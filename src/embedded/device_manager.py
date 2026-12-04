"""Device lifecycle coordinator bridging Module 6 ECGWorker and Module 7 AlertBridge."""

from datetime import datetime, timezone
import logging
import time
from typing import Callable, List, Optional, Union

import numpy as np

from src.decision.types import DecisionEvent
from src.embedded.alert_bridge import AlertBridge
from src.embedded.config import EmbeddedConfig, load_embedded_config
from src.embedded.device_protocol import encode_alert_command
from src.embedded.device_status import ConnectionState, DeviceHealthStatus
from src.embedded.serial_client import (
    BidirectionalSerialTransport,
    DeviceConnectionError,
    EmbeddedDeviceClient,
    InMemorySerialTransport,
    RealPySerialTransport,
)
from src.embedded.simulator import SimulatedEmbeddedDevice
from src.realtime.ecg_worker import ECGInputAdapter, compute_block_quality_flags
from src.realtime.types import ECGSampleBlock

logger = logging.getLogger(__name__)


class EmbeddedECGAdapter:
    """Module 6 ECGInputAdapter backed by EmbeddedDeviceManager's validated serial link."""

    def __init__(self, manager: "EmbeddedDeviceManager") -> None:
        self.manager = manager

    def open(self) -> None:
        self.manager.open()

    def read_block(self) -> ECGSampleBlock:
        return self.manager.read_ecg_block()

    def close(self) -> None:
        self.manager.close()


class EmbeddedDeviceManager:
    """Manages embedded device transport, ECG chunk ingestion, alerts, and safe shutdown."""

    def __init__(
        self,
        cfg: Optional[Union[EmbeddedConfig, str]] = None,
        *,
        transport: Optional[BidirectionalSerialTransport] = None,
        simulator: Optional[SimulatedEmbeddedDevice] = None,
        start_simulator_thread: bool = False,
        simulator_speed: float = 1.0,
    ) -> None:
        if isinstance(cfg, str):
            self.cfg = load_embedded_config(cfg)
        elif cfg is not None:
            self.cfg = cfg
        else:
            self.cfg = load_embedded_config()

        self._simulator: Optional[SimulatedEmbeddedDevice] = simulator
        self._start_sim_thread = bool(start_simulator_thread)
        self._sim_speed = float(simulator_speed)

        if transport is not None:
            resolved_transport = transport
        elif self.cfg.serial.mode == "simulator":
            if self._simulator is None:
                self._simulator = SimulatedEmbeddedDevice(
                    sim_cfg=self.cfg.simulator,
                    alert_limits=self.cfg.alerts,
                )
            resolved_transport = self._simulator.transport
        else:
            resolved_transport = RealPySerialTransport(
                port=self.cfg.serial.port,
                baud_rate=self.cfg.serial.baud_rate,
                read_timeout_sec=self.cfg.serial.read_timeout_sec,
            )

        self.client = EmbeddedDeviceClient(self.cfg, resolved_transport)
        self.alert_bridge = AlertBridge(self.cfg.alerts)

    @property
    def simulator(self) -> Optional[SimulatedEmbeddedDevice]:
        return self._simulator

    def open(self) -> None:
        """Open transport, optionally start simulator worker, and force startup ALL_OFF."""
        if self._simulator is not None and self._start_sim_thread:
            self._simulator.start(speed_multiplier=self._sim_speed)
        self.client.open()
        startup_off = encode_alert_command(self.alert_bridge.build_all_off_command("STARTUP"))
        self.client.send_command_line(startup_off)
        if self._simulator is not None:
            self._simulator.process_inbound_commands()

    def close(self) -> None:
        """Force ALL_OFF safely on hardware/simulator before tearing down transport."""
        try:
            if self.client.transport.is_open():
                off_line = encode_alert_command(
                    self.alert_bridge.build_all_off_command("HOST_SHUTDOWN")
                )
                self.client.send_command_line(off_line)
                if self._simulator is not None:
                    self._simulator.process_inbound_commands()
        finally:
            self.client.close()
            if self._simulator is not None:
                self._simulator.stop()

    def read_ecg_block(self) -> ECGSampleBlock:
        """Collect up to chunk_size_samples valid ECG readings into an ECGSampleBlock."""
        chunk_target = max(1, int(self.cfg.ecg_stream.chunk_size_samples))
        ts_list: List[float] = []
        val_list: List[float] = []
        lead_off_flags: List[bool] = []

        deadline = time.monotonic() + max(0.05, float(self.cfg.serial.read_timeout_sec) * 2.0)
        while len(val_list) < chunk_target:
            rem = max(0.01, deadline - time.monotonic())
            sample = self.client.poll_next_ecg_sample(timeout_sec=rem)
            if sample is None:
                if val_list:
                    break
                raise TimeoutError("Timed out waiting for valid embedded ECG sample block.")
            ts_mono, val, lead_off = sample
            ts_list.append(ts_mono)
            val_list.append(val)
            lead_off_flags.append(lead_off)
            if time.monotonic() >= deadline:
                break

        ts_arr = np.asarray(ts_list, dtype=np.float64)
        val_arr = np.asarray(val_list, dtype=np.float64)
        sat_min = (
            self.cfg.ecg_stream.adc_min_valid - self.cfg.ecg_stream.adc_zero_offset
            if self.cfg.ecg_stream.adc_scale_to_mv is None
            else None
        )
        sat_max = (
            self.cfg.ecg_stream.adc_max_valid - self.cfg.ecg_stream.adc_zero_offset
            if self.cfg.ecg_stream.adc_scale_to_mv is None
            else None
        )
        _, sat_frac, flatline = compute_block_quality_flags(
            val_arr, sat_min=sat_min, sat_max=sat_max
        )
        any_lead_off = any(lead_off_flags)

        return ECGSampleBlock(
            timestamps_monotonic_sec=ts_arr,
            values=val_arr,
            wall_time_iso=datetime.now(timezone.utc).isoformat(),
            sampling_rate_hz_nominal=float(self.cfg.ecg_stream.sampling_rate_hz),
            saturated_fraction=max(sat_frac, 1.0 if any_lead_off else 0.0),
            flatline_flag=bool(flatline or any_lead_off),
            source_name=self.client.transport.description,
        )

    def as_ecg_adapter(self) -> ECGInputAdapter:
        """Expose an ECGInputAdapter directly consumable by Module 6 ECGWorker."""
        return EmbeddedECGAdapter(self)

    def handle_decision_event(self, event: DecisionEvent) -> bool:
        """Translate a Module 7 DecisionEvent via AlertBridge and transmit safely."""
        if not self.client.transport.is_open():
            return False
        cmd_line = self.alert_bridge.encode_from_decision_event(event)
        sent = self.client.send_command_line(cmd_line)
        if sent and self._simulator is not None and not self._start_sim_thread:
            self._simulator.process_inbound_commands()
        return sent

    def cancel_alerts(self, reason: str = "OPERATOR_CANCEL") -> bool:
        """Explicitly clear/silence OLED, buzzer, and vibration motor."""
        if not self.client.transport.is_open():
            return False
        cmd_line = encode_alert_command(self.alert_bridge.build_all_off_command(reason))
        sent = self.client.send_command_line(cmd_line)
        if sent and self._simulator is not None and not self._start_sim_thread:
            self._simulator.process_inbound_commands()
        return sent

    def as_decision_callback(self) -> Callable[[DecisionEvent], None]:
        """Return non-throwing callback compatible with FatigueDecisionEngine.register_callback."""

        def _cb(event: DecisionEvent) -> None:
            try:
                self.handle_decision_event(event)
            except Exception as exc:
                logger.warning("Embedded alert bridge dispatch failed safely: %s", exc)

        return _cb

    def get_status(self) -> DeviceHealthStatus:
        """Return live device health including simulated actuator state when available."""
        status = self.client.get_status()
        if self._simulator is not None:
            status.actuators = self._simulator.get_actuator_state()
        if (
            status.connection_state == ConnectionState.CONNECTED
            and status.last_packet_monotonic_sec is not None
            and (time.monotonic() - status.last_packet_monotonic_sec)
            > self.cfg.serial.heartbeat_timeout_sec
        ):
            status.connection_state = ConnectionState.RECONNECTING
        return status
