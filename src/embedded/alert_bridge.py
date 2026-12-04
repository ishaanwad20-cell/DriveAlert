"""Translates Module 7 symbolic HardwareAlertCue outputs into bounded hardware commands."""

from typing import Optional

from src.decision.types import DecisionEvent, HardwareAlertCue
from src.embedded.config import AlertActuatorLimitsConfig
from src.embedded.device_protocol import AlertCommandPacket, PROTOCOL_VERSION, encode_alert_command


class AlertBridge:
    """Maps Module 7 symbolic alert cues into bounded, safe actuator commands (zero GPIO)."""

    def __init__(self, limits: Optional[AlertActuatorLimitsConfig] = None) -> None:
        self.limits = limits or AlertActuatorLimitsConfig()
        self._cmd_seq: int = 0

    def _next_seq(self) -> int:
        self._cmd_seq += 1
        return self._cmd_seq

    def build_all_off_command(self, reason: str = "ALL_OFF") -> AlertCommandPacket:
        """Create explicit safe-OFF command for startup, cancel, ack, comms loss, and shutdown."""
        return AlertCommandPacket(
            version=PROTOCOL_VERSION,
            seq=self._next_seq(),
            level="INFO",
            decision_state="STANDBY",
            oled_headline="ALL OUTPUTS OFF",
            oled_detail=reason[:48],
            audio_cue_code="NONE",
            haptic_cue_code="NONE",
            max_vibration_ms=0,
            max_buzzer_ms=0,
            repeat_cap=0,
            cancel=True,
            alert_id=None,
        )

    def from_hardware_cue(self, cue: HardwareAlertCue) -> AlertCommandPacket:
        """Translate a Module 7 HardwareAlertCue into a bounded AlertCommandPacket."""
        lim = self.limits
        level = cue.alert_level
        if not cue.should_notify_driver or level == "INFO":
            return AlertCommandPacket(
                version=PROTOCOL_VERSION,
                seq=self._next_seq(),
                level="INFO",
                decision_state=cue.decision_state,
                oled_headline=cue.oled_headline[:24],
                oled_detail=cue.oled_detail[:48],
                audio_cue_code="NONE",
                haptic_cue_code="NONE",
                max_vibration_ms=0,
                max_buzzer_ms=0,
                repeat_cap=0,
                cancel=False,
                alert_id=cue.alert_id,
            )

        if level == "SYSTEM":
            return AlertCommandPacket(
                version=PROTOCOL_VERSION,
                seq=self._next_seq(),
                level="SYSTEM",
                decision_state=cue.decision_state,
                oled_headline=cue.oled_headline[:24],
                oled_detail=cue.oled_detail[:48],
                audio_cue_code=cue.audio_cue_code,
                haptic_cue_code="NONE",
                max_vibration_ms=0,
                max_buzzer_ms=lim.max_buzzer_ms,
                repeat_cap=1,
                cancel=False,
                alert_id=cue.alert_id,
            )

        repeat_cap = 1 if level == "WARNING" else lim.repeat_cap
        return AlertCommandPacket(
            version=PROTOCOL_VERSION,
            seq=self._next_seq(),
            level=level,
            decision_state=cue.decision_state,
            oled_headline=cue.oled_headline[:24],
            oled_detail=cue.oled_detail[:48],
            audio_cue_code=cue.audio_cue_code,
            haptic_cue_code=cue.haptic_cue_code,
            max_vibration_ms=lim.max_vibration_ms,
            max_buzzer_ms=lim.max_buzzer_ms,
            repeat_cap=repeat_cap,
            cancel=False,
            alert_id=cue.alert_id,
        )

    def encode_from_decision_event(self, event: DecisionEvent) -> str:
        """Convert a Module 7 DecisionEvent into an encoded JSON AlertCommandPacket line."""
        return encode_alert_command(self.from_hardware_cue(event.hardware_cue))
