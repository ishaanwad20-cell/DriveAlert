"""DriveAlert Module 8: Embedded protocol, serial client, alert bridge, and simulator."""

from src.embedded.alert_bridge import AlertBridge
from src.embedded.config import (
    AlertActuatorLimitsConfig,
    BoardIdentityConfig,
    ECGStreamProtocolConfig,
    EmbeddedConfig,
    EmbeddedSerialConfig,
    SimulatorConfig,
    load_embedded_config,
    validate_embedded_config,
)
from src.embedded.device_manager import EmbeddedDeviceManager, EmbeddedECGAdapter
from src.embedded.device_protocol import (
    PROTOCOL_VERSION,
    AckPacket,
    AlertCommandPacket,
    ECGSamplePacket,
    HealthTelemetryPacket,
    PacketValidationError,
    decode_packet,
    encode_alert_command,
    encode_ecg_packet,
    encode_health_packet,
    scale_adc_sample,
)
from src.embedded.device_status import (
    ActuatorState,
    BatteryStatus,
    ConnectionState,
    DeviceHealthStatus,
)
from src.embedded.serial_client import (
    BidirectionalSerialTransport,
    DeviceConnectionError,
    EmbeddedDeviceClient,
    InMemorySerialTransport,
    RealPySerialTransport,
)
from src.embedded.simulator import SimulatedEmbeddedDevice

__all__ = [
    "ActuatorState",
    "AlertActuatorLimitsConfig",
    "AlertBridge",
    "AlertCommandPacket",
    "AckPacket",
    "BatteryStatus",
    "BidirectionalSerialTransport",
    "BoardIdentityConfig",
    "ConnectionState",
    "DeviceConnectionError",
    "DeviceHealthStatus",
    "ECGStreamProtocolConfig",
    "ECGSamplePacket",
    "EmbeddedConfig",
    "EmbeddedDeviceClient",
    "EmbeddedDeviceManager",
    "EmbeddedECGAdapter",
    "EmbeddedSerialConfig",
    "HealthTelemetryPacket",
    "InMemorySerialTransport",
    "PROTOCOL_VERSION",
    "PacketValidationError",
    "RealPySerialTransport",
    "SimulatedEmbeddedDevice",
    "SimulatorConfig",
    "decode_packet",
    "encode_alert_command",
    "encode_ecg_packet",
    "encode_health_packet",
    "load_embedded_config",
    "scale_adc_sample",
    "validate_embedded_config",
]
