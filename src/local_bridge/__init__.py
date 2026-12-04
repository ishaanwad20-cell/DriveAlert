"""DriveAlert Module 10.5 local loopback browser camera-to-Module-6 bridge."""

from src.local_bridge.config import LocalBridgeConfig, load_local_bridge_config
from src.local_bridge.frame_queue import BoundedCameraFrameQueue
from src.local_bridge.protocol import (
    DecodedCameraPacket,
    FrameValidationError,
    decode_camera_frame_packet,
    encode_camera_frame_packet,
)
from src.local_bridge.runner import LocalBridgeSessionRunner
from src.local_bridge.security import EphemeralPairingManager
from src.local_bridge.server import LocalCameraBridgeServer
from src.local_bridge.source_adapter import BridgeFrameSource

__all__ = [
    "BoundedCameraFrameQueue",
    "BridgeFrameSource",
    "DecodedCameraPacket",
    "EphemeralPairingManager",
    "FrameValidationError",
    "LocalBridgeConfig",
    "LocalBridgeSessionRunner",
    "LocalCameraBridgeServer",
    "decode_camera_frame_packet",
    "encode_camera_frame_packet",
    "load_local_bridge_config",
]
