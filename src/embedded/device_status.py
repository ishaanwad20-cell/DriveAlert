"""Typed device connection, battery, actuator, and packet health structures."""

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class ConnectionState(str, Enum):
    """Lifecycle connection state for physical or simulated embedded node."""

    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    ERROR = "ERROR"


@dataclass
class BatteryStatus:
    """Optional battery and TP4056 charging status reported by embedded device."""

    supported: bool = False
    voltage_v: Optional[float] = None
    percent: Optional[float] = None
    charging: Optional[bool] = None


@dataclass
class ActuatorState:
    """Safe state snapshot for OLED, buzzer, and coin vibration motor abstractions."""

    oled_headline: str = "STANDBY"
    oled_detail: str = "ALL OUTPUTS OFF"
    buzzer_active: bool = False
    audio_cue_code: str = "NONE"
    vibration_active: bool = False
    haptic_cue_code: str = "NONE"
    last_command_seq: Optional[int] = None
    safe_off_reason: Optional[str] = None


@dataclass
class DeviceHealthStatus:
    """Telemetry summary exposed to Module 6/7 and future Module 9 fleet API."""

    device_id: str
    is_simulated: bool
    connection_state: ConnectionState = ConnectionState.DISCONNECTED
    port_or_transport: str = "unconfigured"
    sampling_rate_hz: float = 0.0
    signal_units: str = "adc_counts"
    uptime_ms: Optional[int] = None
    last_heartbeat_iso: Optional[str] = None
    last_packet_monotonic_sec: Optional[float] = None
    received_packets: int = 0
    valid_ecg_packets: int = 0
    invalid_packets: int = 0
    duplicate_packets: int = 0
    sequence_gaps: int = 0
    lead_off_active: bool = False
    battery: BatteryStatus = field(default_factory=BatteryStatus)
    actuators: ActuatorState = field(default_factory=ActuatorState)
    last_error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize status safely for telemetry or Module 9 backend consumption."""
        payload = asdict(self)
        payload["connection_state"] = self.connection_state.value
        return payload
