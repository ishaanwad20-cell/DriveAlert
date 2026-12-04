"""Host-side simulated embedded ESP32 + AD8232 hardware device (non-physiological)."""

import math
import threading
import time
from typing import Optional, Set

from src.embedded.config import AlertActuatorLimitsConfig, SimulatorConfig
from src.embedded.device_protocol import (
    AlertCommandPacket,
    decode_packet,
    encode_ecg_packet,
    encode_health_packet,
)
from src.embedded.device_status import ActuatorState
from src.embedded.serial_client import InMemorySerialTransport


def _synthetic_adc_ecg(t_sec: float, *, bpm: float, zero_offset: float, amp_counts: float) -> int:
    """Deterministic synthetic QRS waveform scaled into 12-bit ADC counts (test signal only)."""
    rr = 60.0 / max(30.0, bpm)
    phase = (t_sec % rr) - 0.35 * rr
    qrs = math.exp(-0.5 * (phase / 0.012) ** 2)
    q_dip = -0.22 * math.exp(-0.5 * ((phase + 0.025) / 0.008) ** 2)
    t_wave = 0.28 * math.exp(-0.5 * ((phase - 0.22) / 0.045) ** 2)
    wander = 0.03 * math.sin(2.0 * math.pi * 0.25 * t_sec)
    raw = zero_offset + amp_counts * (qrs + q_dip + t_wave + wander)
    return int(max(0, min(4095, round(raw))))


class SimulatedEmbeddedDevice:
    """Host-side Mac simulator emulating ECG ADC stream, battery, OLED, buzzer, & vibration."""

    def __init__(
        self,
        sim_cfg: Optional[SimulatorConfig] = None,
        alert_limits: Optional[AlertActuatorLimitsConfig] = None,
        transport: Optional[InMemorySerialTransport] = None,
        *,
        drop_seq_indices: Optional[Set[int]] = None,
        duplicate_seq_indices: Optional[Set[int]] = None,
        corrupt_packet_indices: Optional[Set[int]] = None,
        out_of_range_indices: Optional[Set[int]] = None,
    ) -> None:
        self.sim_cfg = sim_cfg or SimulatorConfig()
        self.alert_limits = alert_limits or AlertActuatorLimitsConfig()
        self.transport = transport or InMemorySerialTransport(
            name=f"simulator:{self.sim_cfg.device_id}"
        )

        # Optional fault injection controls for unit & integration verification
        self.drop_seq_indices: Set[int] = set(drop_seq_indices or ())
        self.duplicate_seq_indices: Set[int] = set(duplicate_seq_indices or ())
        self.corrupt_packet_indices: Set[int] = set(corrupt_packet_indices or ())
        self.out_of_range_indices: Set[int] = set(out_of_range_indices or ())

        self._lock = threading.RLock()
        self._seq: int = 0
        self._health_seq: int = 0
        self._sim_time_ms: float = 0.0
        self._battery_pct: float = float(self.sim_cfg.initial_battery_pct)
        self._battery_v: float = float(self.sim_cfg.initial_battery_voltage_v)
        self._lead_off: bool = False
        self._actuators = ActuatorState(oled_headline="SIMULATOR READY", oled_detail="ALL OUTPUTS OFF")
        self._last_cmd_mono: Optional[float] = None
        self._pulse_started_mono: Optional[float] = None

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_lead_off(self, lead_off: bool) -> None:
        with self._lock:
            self._lead_off = bool(lead_off)

    def simulate_disconnect(self) -> None:
        with self._lock:
            self._actuators.buzzer_active = False
            self._actuators.vibration_active = False
            self._actuators.safe_off_reason = "COMMS_DISCONNECTED"
        self.transport.set_link_connected(False)

    def simulate_reconnect(self) -> None:
        self.transport.set_link_connected(True)

    def emit_next_sample(self) -> Optional[str]:
        """Generate one simulated ECG packet (respecting injected packet faults)."""
        with self._lock:
            self._seq += 1
            seq = self._seq
            dt_ms = 1000.0 / float(self.sim_cfg.sampling_rate_hz)
            ts_ms = self._sim_time_ms
            self._sim_time_ms += dt_ms

            if seq in self.drop_seq_indices:
                return None

            if seq in self.corrupt_packet_indices:
                bad_line = '{"v":1,"type":"ecg","corrupt":true'  # invalid JSON
                self.transport.push_from_device(bad_line)
                return bad_line

            if seq in self.out_of_range_indices:
                bad_adc = 9999.0  # outside 12-bit [0, 4095]
                line = encode_ecg_packet(
                    device_id=self.sim_cfg.device_id,
                    seq=seq,
                    timestamp_ms=ts_ms,
                    raw_adc=bad_adc,
                    lead_off=self._lead_off,
                    is_simulated=True,
                )
                self.transport.push_from_device(line)
                return line

            raw_adc = (
                2048
                if self._lead_off
                else _synthetic_adc_ecg(
                    ts_ms / 1000.0,
                    bpm=self.sim_cfg.heart_rate_bpm,
                    zero_offset=self.sim_cfg.adc_zero_offset,
                    amp_counts=self.sim_cfg.adc_amplitude_counts,
                )
            )
            line = encode_ecg_packet(
                device_id=self.sim_cfg.device_id,
                seq=seq,
                timestamp_ms=ts_ms,
                raw_adc=raw_adc,
                lead_off=self._lead_off,
                is_simulated=True,
            )
            self.transport.push_from_device(line)
            if seq in self.duplicate_seq_indices:
                self.transport.push_from_device(line)
            return line

    def emit_health_packet(self) -> str:
        """Emit simulated device health and TP4056 battery telemetry."""
        with self._lock:
            self._health_seq += 1
            if self.sim_cfg.battery_supported:
                delta = 0.02 if self.sim_cfg.is_charging else -0.005
                self._battery_pct = max(0.0, min(100.0, self._battery_pct + delta))
                self._battery_v = round(3.2 + 0.01 * self._battery_pct, 3)

            line = encode_health_packet(
                device_id=self.sim_cfg.device_id,
                seq=self._health_seq,
                timestamp_ms=self._sim_time_ms,
                uptime_ms=int(round(self._sim_time_ms)),
                lead_off=self._lead_off,
                battery_supported=self.sim_cfg.battery_supported,
                battery_v=self._battery_v if self.sim_cfg.battery_supported else None,
                battery_pct=round(self._battery_pct, 2) if self.sim_cfg.battery_supported else None,
                charging=self.sim_cfg.is_charging if self.sim_cfg.battery_supported else None,
                is_simulated=True,
            )
            self.transport.push_from_device(line)
            return line

    def process_inbound_commands(self, *, now_monotonic_sec: Optional[float] = None) -> None:
        """Consume outbound host AlertCommandPackets and enforce safe timeout bounds."""
        now_m = time.monotonic() if now_monotonic_sec is None else float(now_monotonic_sec)
        while True:
            raw = self.transport.pop_for_device(timeout_sec=0.0)
            if raw is None:
                break
            try:
                pkt = decode_packet(raw)
            except Exception:
                continue
            if not isinstance(pkt, AlertCommandPacket):
                continue
            with self._lock:
                self._last_cmd_mono = now_m
                self._actuators.last_command_seq = pkt.seq
                self._actuators.oled_headline = pkt.oled_headline
                self._actuators.oled_detail = pkt.oled_detail
                if pkt.cancel or pkt.level == "INFO":
                    self._actuators.buzzer_active = False
                    self._actuators.vibration_active = False
                    self._actuators.audio_cue_code = "NONE"
                    self._actuators.haptic_cue_code = "NONE"
                    self._actuators.safe_off_reason = "COMMAND_INFO_OR_CANCEL"
                else:
                    self._actuators.audio_cue_code = pkt.audio_cue_code
                    self._actuators.haptic_cue_code = pkt.haptic_cue_code
                    self._actuators.buzzer_active = pkt.audio_cue_code != "NONE"
                    self._actuators.vibration_active = (
                        pkt.haptic_cue_code != "NONE" and pkt.max_vibration_ms > 0
                    )
                    self._actuators.safe_off_reason = None
                    self._pulse_started_mono = now_m

        # Enforce comms-loss & bounded vibration duration checks
        with self._lock:
            if (
                self._last_cmd_mono is not None
                and (now_m - self._last_cmd_mono) > self.alert_limits.comms_loss_safe_off_sec
                and (self._actuators.buzzer_active or self._actuators.vibration_active)
            ):
                self._actuators.buzzer_active = False
                self._actuators.vibration_active = False
                self._actuators.safe_off_reason = "COMMS_TIMEOUT_SAFE_OFF"
            if (
                self._actuators.vibration_active
                and self._pulse_started_mono is not None
                and (now_m - self._pulse_started_mono) * 1000.0 >= self.alert_limits.max_vibration_ms
            ):
                self._actuators.vibration_active = False

    def get_actuator_state(self) -> ActuatorState:
        with self._lock:
            return ActuatorState(
                oled_headline=self._actuators.oled_headline,
                oled_detail=self._actuators.oled_detail,
                buzzer_active=self._actuators.buzzer_active,
                audio_cue_code=self._actuators.audio_cue_code,
                vibration_active=self._actuators.vibration_active,
                haptic_cue_code=self._actuators.haptic_cue_code,
                last_command_seq=self._actuators.last_command_seq,
                safe_off_reason=self._actuators.safe_off_reason,
            )

    def _run_loop(self, speed_multiplier: float) -> None:
        sample_interval = (1.0 / float(self.sim_cfg.sampling_rate_hz)) / max(0.01, speed_multiplier)
        health_every = max(1, int(round(self.sim_cfg.sampling_rate_hz)))
        step = 0
        while not self._stop_event.is_set():
            self.emit_next_sample()
            step += 1
            if step % health_every == 0:
                self.emit_health_packet()
            self.process_inbound_commands()
            if self._stop_event.wait(sample_interval):
                break

    def start(self, *, speed_multiplier: float = 1.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(speed_multiplier,),
            name="DriveAlert-SimulatedEmbeddedDevice",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_sec: float = 2.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_sec)
        with self._lock:
            self._actuators.buzzer_active = False
            self._actuators.vibration_active = False
            self._actuators.safe_off_reason = "DEVICE_SHUTDOWN"
