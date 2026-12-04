"""Configuration loading and validation for Module 8 embedded integration & simulator."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Union

import yaml


@dataclass
class BoardIdentityConfig:
    """Board metadata enforcing explicit confirmation before assigning GPIO/Vref."""

    model: str = "UNCONFIRMED_ESP32_CAM_PLUS_BASE"
    gpio_confirmed: bool = False
    adc_resolution_bits: int = 12
    adc_vref_volts: Optional[float] = None


@dataclass
class EmbeddedSerialConfig:
    """Bidirectional serial transport settings (no hardcoded OS port names)."""

    mode: str = "simulator"  # "serial" or "simulator"
    port: Optional[str] = None
    baud_rate: int = 115200
    read_timeout_sec: float = 0.2
    reconnect_interval_sec: float = 2.0
    heartbeat_timeout_sec: float = 5.0
    max_consecutive_errors: int = 10


@dataclass
class ECGStreamProtocolConfig:
    """Wire protocol, sampling rate, and explicit ADC scaling configuration."""

    protocol_version: int = 1
    device_id: str = "drivealert-node-01"
    sampling_rate_hz: float = 250.0
    chunk_size_samples: int = 32
    adc_zero_offset: float = 2048.0
    adc_scale_to_mv: Optional[float] = None
    adc_min_valid: float = 0.0
    adc_max_valid: float = 4095.0


@dataclass
class AlertActuatorLimitsConfig:
    """Hardware-agnostic safety bounds for alerts pushed to embedded actuators."""

    max_vibration_ms: int = 800
    vibration_cooldown_ms: int = 1500
    max_buzzer_ms: int = 500
    repeat_cap: int = 3
    comms_loss_safe_off_sec: float = 5.0
    ack_timeout_sec: float = 10.0


@dataclass
class SimulatorConfig:
    """Host-side simulated embedded device parameters (clearly labelled non-physiological)."""

    device_id: str = "sim-esp32-01"
    heart_rate_bpm: float = 72.0
    sampling_rate_hz: float = 250.0
    adc_zero_offset: float = 2048.0
    adc_amplitude_counts: float = 700.0
    battery_supported: bool = True
    initial_battery_pct: float = 88.0
    initial_battery_voltage_v: float = 3.98
    is_charging: bool = False


@dataclass
class EmbeddedConfig:
    """Top-level Module 8 embedded & simulator configuration."""

    board: BoardIdentityConfig = field(default_factory=BoardIdentityConfig)
    serial: EmbeddedSerialConfig = field(default_factory=EmbeddedSerialConfig)
    ecg_stream: ECGStreamProtocolConfig = field(default_factory=ECGStreamProtocolConfig)
    alerts: AlertActuatorLimitsConfig = field(default_factory=AlertActuatorLimitsConfig)
    simulator: SimulatorConfig = field(default_factory=SimulatorConfig)


def validate_embedded_config(cfg: EmbeddedConfig) -> EmbeddedConfig:
    """Validate protocol, sampling, ADC bounds, and alert safety parameters."""
    if cfg.serial.mode not in {"serial", "simulator"}:
        raise ValueError(f"Unsupported serial.mode '{cfg.serial.mode}'; use 'serial' or 'simulator'.")
    if cfg.serial.baud_rate <= 0:
        raise ValueError("serial.baud_rate must be positive.")
    if cfg.ecg_stream.sampling_rate_hz <= 0.0:
        raise ValueError("ecg_stream.sampling_rate_hz must be positive.")
    if cfg.ecg_stream.adc_max_valid <= cfg.ecg_stream.adc_min_valid:
        raise ValueError("ecg_stream.adc_max_valid must exceed adc_min_valid.")
    if cfg.ecg_stream.adc_scale_to_mv is not None and cfg.ecg_stream.adc_scale_to_mv <= 0.0:
        raise ValueError("ecg_stream.adc_scale_to_mv must be positive when configured.")
    if cfg.alerts.max_vibration_ms < 0 or cfg.alerts.max_buzzer_ms < 0 or cfg.alerts.repeat_cap < 0:
        raise ValueError("Alert actuator bounds must be non-negative.")
    if cfg.simulator.sampling_rate_hz <= 0.0 or cfg.simulator.heart_rate_bpm <= 0.0:
        raise ValueError("Simulator sampling_rate_hz and heart_rate_bpm must be positive.")
    return cfg


def load_embedded_config(config_path: Union[str, Path] = "configs/embedded.yaml") -> EmbeddedConfig:
    """Load and validate Module 8 configuration from YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Embedded config not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    b = raw.get("board", {})
    s = raw.get("serial", {})
    e = raw.get("ecg_stream", {})
    a = raw.get("alerts", {})
    sim = raw.get("simulator", {})

    cfg = EmbeddedConfig(
        board=BoardIdentityConfig(
            model=str(b.get("model", "UNCONFIRMED_ESP32_CAM_PLUS_BASE")),
            gpio_confirmed=bool(b.get("gpio_confirmed", False)),
            adc_resolution_bits=int(b.get("adc_resolution_bits", 12)),
            adc_vref_volts=(
                float(b["adc_vref_volts"]) if b.get("adc_vref_volts") is not None else None
            ),
        ),
        serial=EmbeddedSerialConfig(
            mode=str(s.get("mode", "simulator")),
            port=s.get("port"),
            baud_rate=int(s.get("baud_rate", 115200)),
            read_timeout_sec=float(s.get("read_timeout_sec", 0.2)),
            reconnect_interval_sec=float(s.get("reconnect_interval_sec", 2.0)),
            heartbeat_timeout_sec=float(s.get("heartbeat_timeout_sec", 5.0)),
            max_consecutive_errors=int(s.get("max_consecutive_errors", 10)),
        ),
        ecg_stream=ECGStreamProtocolConfig(
            protocol_version=int(e.get("protocol_version", 1)),
            device_id=str(e.get("device_id", "drivealert-node-01")),
            sampling_rate_hz=float(e.get("sampling_rate_hz", 250.0)),
            chunk_size_samples=int(e.get("chunk_size_samples", 32)),
            adc_zero_offset=float(e.get("adc_zero_offset", 2048.0)),
            adc_scale_to_mv=(
                float(e["adc_scale_to_mv"]) if e.get("adc_scale_to_mv") is not None else None
            ),
            adc_min_valid=float(e.get("adc_min_valid", 0.0)),
            adc_max_valid=float(e.get("adc_max_valid", 4095.0)),
        ),
        alerts=AlertActuatorLimitsConfig(
            max_vibration_ms=int(a.get("max_vibration_ms", 800)),
            vibration_cooldown_ms=int(a.get("vibration_cooldown_ms", 1500)),
            max_buzzer_ms=int(a.get("max_buzzer_ms", 500)),
            repeat_cap=int(a.get("repeat_cap", 3)),
            comms_loss_safe_off_sec=float(a.get("comms_loss_safe_off_sec", 5.0)),
            ack_timeout_sec=float(a.get("ack_timeout_sec", 10.0)),
        ),
        simulator=SimulatorConfig(
            device_id=str(sim.get("device_id", "sim-esp32-01")),
            heart_rate_bpm=float(sim.get("heart_rate_bpm", 72.0)),
            sampling_rate_hz=float(sim.get("sampling_rate_hz", 250.0)),
            adc_zero_offset=float(sim.get("adc_zero_offset", 2048.0)),
            adc_amplitude_counts=float(sim.get("adc_amplitude_counts", 700.0)),
            battery_supported=bool(sim.get("battery_supported", True)),
            initial_battery_pct=float(sim.get("initial_battery_pct", 88.0)),
            initial_battery_voltage_v=float(sim.get("initial_battery_voltage_v", 3.98)),
            is_charging=bool(sim.get("is_charging", False)),
        ),
    )
    return validate_embedded_config(cfg)
