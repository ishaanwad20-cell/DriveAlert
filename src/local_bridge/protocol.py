"""Binary JPEG frame packet validation and safe OpenCV decoding."""

from __future__ import annotations

from dataclasses import dataclass
import math
import struct
from typing import Tuple

import cv2
import numpy as np


FRAME_PACKET_MAGIC = b"DAFM"
FRAME_HEADER_FORMAT = ">4sId"  # magic (4s), seq (uint32 BE), client_ts_ms (float64 BE)
FRAME_HEADER_SIZE = struct.calcsize(FRAME_HEADER_FORMAT)  # 16 bytes
JPEG_SOI_MARKER = b"\xff\xd8"


class FrameValidationError(ValueError):
    """Raised when an incoming camera frame packet is malformed or oversized."""


@dataclass(frozen=True)
class DecodedCameraPacket:
    """Validated decoded BGR frame packet ready for bounded queueing."""

    seq: int
    client_ts_ms: float
    frame_bgr: np.ndarray
    width: int
    height: int
    payload_bytes: int


def encode_camera_frame_packet(
    seq: int, client_ts_ms: float, jpeg_bytes: bytes
) -> bytes:
    """Encode a compact 16-byte header + raw JPEG frame packet (used in tests/clients)."""
    if seq < 0 or seq > 0xFFFFFFFF:
        raise ValueError("seq out of uint32 bounds")
    if not math.isfinite(client_ts_ms):
        raise ValueError("client_ts_ms must be finite")
    header = struct.pack(FRAME_HEADER_FORMAT, FRAME_PACKET_MAGIC, seq, client_ts_ms)
    return header + jpeg_bytes


def decode_camera_frame_packet(
    packet: bytes,
    *,
    max_payload_bytes: int,
    max_width: int,
    max_height: int,
) -> DecodedCameraPacket:
    """Validate and safely decode a browser JPEG binary packet into BGR ndarray."""
    if not isinstance(packet, (bytes, bytearray)):
        raise FrameValidationError("Camera frame payload must be binary bytes")

    payload_len = len(packet)
    if payload_len <= FRAME_HEADER_SIZE:
        raise FrameValidationError("Frame packet shorter than required header")

    if payload_len - FRAME_HEADER_SIZE > max_payload_bytes:
        raise FrameValidationError(
            f"JPEG payload ({payload_len - FRAME_HEADER_SIZE} bytes) exceeds limit ({max_payload_bytes} bytes)"
        )

    magic, seq, client_ts_ms = struct.unpack(
        FRAME_HEADER_FORMAT, packet[:FRAME_HEADER_SIZE]
    )
    if magic != FRAME_PACKET_MAGIC:
        raise FrameValidationError("Invalid DriveAlert frame packet magic header")

    if not math.isfinite(client_ts_ms) or client_ts_ms < 0.0:
        raise FrameValidationError("Invalid client timestamp in frame header")

    jpeg_bytes = packet[FRAME_HEADER_SIZE:]
    if len(jpeg_bytes) < 4 or not jpeg_bytes.startswith(JPEG_SOI_MARKER):
        raise FrameValidationError("Payload is not a valid JPEG byte stream")

    np_buf = np.frombuffer(jpeg_bytes, dtype=np.uint8)
    frame_bgr = cv2.imdecode(np_buf, cv2.IMREAD_COLOR)
    if frame_bgr is None or frame_bgr.size == 0 or frame_bgr.ndim != 3:
        raise FrameValidationError("OpenCV failed to decode valid 3-channel JPEG frame")

    height, width, channels = frame_bgr.shape
    if channels != 3:
        raise FrameValidationError(f"Expected 3 BGR channels, got {channels}")
    if width <= 0 or height <= 0 or width > max_width or height > max_height:
        raise FrameValidationError(
            f"Decoded frame dimensions {width}x{height} exceed {max_width}x{max_height}"
        )

    return DecodedCameraPacket(
        seq=seq,
        client_ts_ms=client_ts_ms,
        frame_bgr=frame_bgr,
        width=width,
        height=height,
        payload_bytes=len(jpeg_bytes),
    )
