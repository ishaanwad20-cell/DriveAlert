"""Versioned newline-delimited JSON serial protocol compatible with Module 6."""

from dataclasses import dataclass
import json
import math
from typing import Any, Dict, Optional, Union

PROTOCOL_VERSION = 1


class PacketValidationError(ValueError):
    """Raised when an inbound or outbound embedded protocol line fails validation."""


@dataclass(frozen=True)
class ECGSamplePacket:
    """Validated inbound ECG sample packet from an embedded node or simulator."""

    version: int
    device_id: str
    seq: int
    timestamp_ms: float
    raw_adc: float
    scaled_value: float
    units: str
    adc_bits: int = 12
    lead_off: bool = False
    is_simulated: bool = False


@dataclass(frozen=True)
class HealthTelemetryPacket:
    """Validated periodic device health & optional battery packet."""

    version: int
    device_id: str
    seq: int
    timestamp_ms: float
    uptime_ms: int
    lead_off: bool
    battery_supported: bool
    battery_v: Optional[float] = None
    battery_pct: Optional[float] = None
    charging: Optional[bool] = None
    is_simulated: bool = False


@dataclass(frozen=True)
class AlertCommandPacket:
    """Outbound hardware-agnostic alert command delivered to OLED/buzzer/vibration HAL."""

    version: int
    seq: int
    level: str                 # INFO, WARNING, HIGH_PRIORITY, SYSTEM
    decision_state: str
    oled_headline: str
    oled_detail: str
    audio_cue_code: str
    haptic_cue_code: str
    max_vibration_ms: int
    max_buzzer_ms: int
    repeat_cap: int
    cancel: bool = False
    alert_id: Optional[str] = None


@dataclass(frozen=True)
class AckPacket:
    """Acknowledgement packet sent either by operator button or device confirm."""

    version: int
    device_id: str
    seq: int
    timestamp_ms: float
    alert_id: Optional[str]
    acknowledged: bool


DecodedPacket = Union[ECGSamplePacket, HealthTelemetryPacket, AlertCommandPacket, AckPacket]


def scale_adc_sample(
    raw_adc: float,
    *,
    adc_zero_offset: float = 2048.0,
    adc_scale_to_mv: Optional[float] = None,
) -> tuple[float, str]:
    """Scale raw ADC counts explicitly without guessing unverified Vref.

    If adc_scale_to_mv is None, returns (raw_adc - adc_zero_offset, 'adc_counts').
    If adc_scale_to_mv is configured (>0), returns ((raw_adc - adc_zero_offset) * scale, 'mV').
    """
    centered = float(raw_adc) - float(adc_zero_offset)
    if adc_scale_to_mv is not None:
        return centered * float(adc_scale_to_mv), "mV"
    return centered, "adc_counts"


def _require_finite_number(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise PacketValidationError(f"Field '{name}' must be numeric, got {type(val).__name__}.")
    num = float(val)
    if not math.isfinite(num):
        raise PacketValidationError(f"Field '{name}' must be finite, got {val}.")
    return num


def _require_non_neg_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        raise PacketValidationError(f"Field '{name}' must be a non-negative integer, got {val!r}.")
    return int(val)


def _require_str(val: Any, name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise PacketValidationError(f"Field '{name}' must be a non-empty string.")
    return val.strip()


def encode_ecg_packet(
    *,
    device_id: str,
    seq: int,
    timestamp_ms: float,
    raw_adc: float,
    adc_bits: int = 12,
    lead_off: bool = False,
    is_simulated: bool = False,
) -> str:
    """Encode a newline-free JSON ECG packet compatible with Module 6 SerialECGAdapter('json_line')."""
    payload: Dict[str, Any] = {
        "v": PROTOCOL_VERSION,
        "type": "ecg",
        "device_id": device_id,
        "seq": int(seq),
        "timestamp": round(float(timestamp_ms), 3),
        "ecg": round(float(raw_adc), 4),
        "adc_bits": int(adc_bits),
        "lead_off": bool(lead_off),
        "simulated": bool(is_simulated),
    }
    return json.dumps(payload, separators=(",", ":"))


def encode_health_packet(
    *,
    device_id: str,
    seq: int,
    timestamp_ms: float,
    uptime_ms: int,
    lead_off: bool = False,
    battery_supported: bool = False,
    battery_v: Optional[float] = None,
    battery_pct: Optional[float] = None,
    charging: Optional[bool] = None,
    is_simulated: bool = False,
) -> str:
    """Encode periodic health and optional battery status JSON line."""
    payload: Dict[str, Any] = {
        "v": PROTOCOL_VERSION,
        "type": "health",
        "device_id": device_id,
        "seq": int(seq),
        "timestamp": round(float(timestamp_ms), 3),
        "uptime_ms": int(uptime_ms),
        "lead_off": bool(lead_off),
        "battery_supported": bool(battery_supported),
        "simulated": bool(is_simulated),
    }
    if battery_supported:
        payload["battery_v"] = battery_v
        payload["battery_pct"] = battery_pct
        payload["charging"] = charging
    return json.dumps(payload, separators=(",", ":"))


def encode_alert_command(cmd: AlertCommandPacket) -> str:
    """Encode an outbound AlertCommandPacket as a compact JSON line."""
    payload = {
        "v": cmd.version,
        "type": "alert",
        "seq": cmd.seq,
        "level": cmd.level,
        "decision_state": cmd.decision_state,
        "oled_headline": cmd.oled_headline,
        "oled_detail": cmd.oled_detail,
        "audio_cue_code": cmd.audio_cue_code,
        "haptic_cue_code": cmd.haptic_cue_code,
        "max_vibration_ms": cmd.max_vibration_ms,
        "max_buzzer_ms": cmd.max_buzzer_ms,
        "repeat_cap": cmd.repeat_cap,
        "cancel": bool(cmd.cancel),
        "alert_id": cmd.alert_id,
    }
    return json.dumps(payload, separators=(",", ":"))


def decode_packet(
    line: str,
    *,
    adc_min_valid: float = 0.0,
    adc_max_valid: float = 4095.0,
    adc_zero_offset: float = 2048.0,
    adc_scale_to_mv: Optional[float] = None,
) -> DecodedPacket:
    """Parse and strictly validate a newline-delimited protocol packet."""
    if not isinstance(line, str) or not line.strip():
        raise PacketValidationError("Empty protocol line.")
    try:
        obj = json.loads(line)
    except json.JSONDecodeError as exc:
        raise PacketValidationError(f"Malformed JSON packet: {exc}") from exc

    if not isinstance(obj, dict):
        raise PacketValidationError("Protocol packet must be a JSON object.")

    version = _require_non_neg_int(obj.get("v"), "v")
    if version != PROTOCOL_VERSION:
        raise PacketValidationError(f"Unsupported protocol version {version}; expected {PROTOCOL_VERSION}.")

    ptype = _require_str(obj.get("type"), "type")

    if ptype == "ecg":
        dev_id = _require_str(obj.get("device_id"), "device_id")
        seq = _require_non_neg_int(obj.get("seq"), "seq")
        ts_ms = _require_finite_number(obj.get("timestamp"), "timestamp")
        raw_adc = _require_finite_number(obj.get("ecg"), "ecg")
        if raw_adc < adc_min_valid or raw_adc > adc_max_valid:
            raise PacketValidationError(
                f"ECG ADC sample {raw_adc} outside configured bounds [{adc_min_valid}, {adc_max_valid}]."
            )
        adc_bits = _require_non_neg_int(obj.get("adc_bits", 12), "adc_bits")
        lead_off = bool(obj.get("lead_off", False))
        simulated = bool(obj.get("simulated", False))
        scaled, units = scale_adc_sample(
            raw_adc, adc_zero_offset=adc_zero_offset, adc_scale_to_mv=adc_scale_to_mv
        )
        return ECGSamplePacket(
            version=version,
            device_id=dev_id,
            seq=seq,
            timestamp_ms=ts_ms,
            raw_adc=raw_adc,
            scaled_value=scaled,
            units=units,
            adc_bits=adc_bits,
            lead_off=lead_off,
            is_simulated=simulated,
        )

    if ptype == "health":
        dev_id = _require_str(obj.get("device_id"), "device_id")
        seq = _require_non_neg_int(obj.get("seq"), "seq")
        ts_ms = _require_finite_number(obj.get("timestamp"), "timestamp")
        uptime_ms = _require_non_neg_int(obj.get("uptime_ms", 0), "uptime_ms")
        lead_off = bool(obj.get("lead_off", False))
        bat_sup = bool(obj.get("battery_supported", False))
        bat_v = (
            _require_finite_number(obj["battery_v"], "battery_v")
            if bat_sup and obj.get("battery_v") is not None
            else None
        )
        bat_pct = (
            _require_finite_number(obj["battery_pct"], "battery_pct")
            if bat_sup and obj.get("battery_pct") is not None
            else None
        )
        charging = bool(obj["charging"]) if bat_sup and obj.get("charging") is not None else None
        return HealthTelemetryPacket(
            version=version,
            device_id=dev_id,
            seq=seq,
            timestamp_ms=ts_ms,
            uptime_ms=uptime_ms,
            lead_off=lead_off,
            battery_supported=bat_sup,
            battery_v=bat_v,
            battery_pct=bat_pct,
            charging=charging,
            is_simulated=bool(obj.get("simulated", False)),
        )

    if ptype == "alert":
        seq = _require_non_neg_int(obj.get("seq"), "seq")
        level = _require_str(obj.get("level"), "level")
        dec_state = _require_str(obj.get("decision_state"), "decision_state")
        return AlertCommandPacket(
            version=version,
            seq=seq,
            level=level,
            decision_state=dec_state,
            oled_headline=str(obj.get("oled_headline", "")),
            oled_detail=str(obj.get("oled_detail", "")),
            audio_cue_code=str(obj.get("audio_cue_code", "NONE")),
            haptic_cue_code=str(obj.get("haptic_cue_code", "NONE")),
            max_vibration_ms=_require_non_neg_int(obj.get("max_vibration_ms", 800), "max_vibration_ms"),
            max_buzzer_ms=_require_non_neg_int(obj.get("max_buzzer_ms", 500), "max_buzzer_ms"),
            repeat_cap=_require_non_neg_int(obj.get("repeat_cap", 3), "repeat_cap"),
            cancel=bool(obj.get("cancel", False)),
            alert_id=obj.get("alert_id"),
        )

    if ptype == "ack":
        dev_id = _require_str(obj.get("device_id"), "device_id")
        seq = _require_non_neg_int(obj.get("seq"), "seq")
        ts_ms = _require_finite_number(obj.get("timestamp"), "timestamp")
        return AckPacket(
            version=version,
            device_id=dev_id,
            seq=seq,
            timestamp_ms=ts_ms,
            alert_id=obj.get("alert_id"),
            acknowledged=bool(obj.get("acknowledged", True)),
        )

    raise PacketValidationError(f"Unsupported protocol packet type '{ptype}'.")
