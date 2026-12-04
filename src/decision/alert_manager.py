"""Hardware-agnostic alert lifecycle, cooldown, escalation, and acknowledgement manager."""

from copy import deepcopy
from typing import Dict, List, Optional, Tuple
import uuid

from src.decision.config import AlertManagerConfig
from src.decision.types import (
    AcknowledgementStatus,
    AlertLevel,
    AlertRecord,
    DecisionState,
    FusedEvidence,
    HardwareAlertCue,
    TemporalEvaluation,
)

_SEVERITY_RANK: Dict[AlertLevel, int] = {
    AlertLevel.INFO: 0,
    AlertLevel.SYSTEM: 1,
    AlertLevel.WARNING: 2,
    AlertLevel.HIGH_PRIORITY: 3,
}


class AlertManager:
    """Manages alert creation, escalation, acknowledgement, recovery, and cooldowns."""

    def __init__(self, config: AlertManagerConfig, *, session_id: str) -> None:
        self.config = config
        self.session_id = session_id
        self.reset()

    def reset(self) -> None:
        """Clear active alert and cooldown state."""
        self._active_alert: Optional[AlertRecord] = None
        self._history: List[AlertRecord] = []
        self._last_alert_monotonic_by_level: Dict[AlertLevel, float] = {}

    @property
    def active_alert(self) -> Optional[AlertRecord]:
        return deepcopy(self._active_alert) if self._active_alert is not None else None

    @property
    def alert_history(self) -> List[AlertRecord]:
        return [deepcopy(a) for a in self._history]

    def acknowledge_active_alert(
        self,
        *,
        acknowledged_by: str = "operator",
        timestamp_iso: str = "",
    ) -> Optional[AlertRecord]:
        """Acknowledge the currently active alert if unacknowledged."""
        if self._active_alert is None:
            return None
        self._active_alert.acknowledgement_status = AcknowledgementStatus.ACKNOWLEDGED
        self._active_alert.acknowledged_by = str(acknowledged_by)
        self._active_alert.acknowledged_at_iso = timestamp_iso or self._active_alert.updated_at_iso
        return deepcopy(self._active_alert)

    def _in_cooldown(self, level: AlertLevel, monotonic_sec: float) -> bool:
        last_t = self._last_alert_monotonic_by_level.get(level)
        if last_t is None:
            return False
        return (float(monotonic_sec) - last_t) < self.config.cooldown_sec

    def _build_hardware_cue(
        self,
        *,
        level: AlertLevel,
        state: DecisionState,
        active: Optional[AlertRecord],
        explanation: str,
    ) -> HardwareAlertCue:
        unacked = active is not None and active.acknowledgement_status == AcknowledgementStatus.UNACKNOWLEDGED
        if level == AlertLevel.HIGH_PRIORITY:
            return HardwareAlertCue(
                alert_id=active.alert_id if active else None,
                alert_level=level.value,
                decision_state=state.value,
                should_notify_driver=unacked,
                requires_acknowledgement=True,
                oled_headline="PROMPT REVIEW",
                oled_detail="Persistent fatigue proxy evidence",
                audio_cue_code="DOUBLE_CHIME" if unacked else "NONE",
                haptic_cue_code="PERSISTENT_PULSE" if unacked else "NONE",
            )
        if level == AlertLevel.WARNING:
            return HardwareAlertCue(
                alert_id=active.alert_id if active else None,
                alert_level=level.value,
                decision_state=state.value,
                should_notify_driver=unacked,
                requires_acknowledgement=True,
                oled_headline="ATTENTION CHECK",
                oled_detail="Fatigue indicator elevated",
                audio_cue_code="SOFT_CHIME" if unacked else "NONE",
                haptic_cue_code="GENTLE_PULSE" if unacked else "NONE",
            )
        if level == AlertLevel.SYSTEM:
            return HardwareAlertCue(
                alert_id=active.alert_id if active else None,
                alert_level=level.value,
                decision_state=state.value,
                should_notify_driver=unacked,
                requires_acknowledgement=False,
                oled_headline="SENSOR CHECK",
                oled_detail=state.value.replace("_", " "),
                audio_cue_code="SYSTEM_BEEP" if unacked else "NONE",
                haptic_cue_code="NONE",
            )
        headline = "LIMITED MONITOR" if state == DecisionState.LIMITED_MONITORING else "MONITORING OK"
        return HardwareAlertCue(
            alert_id=None,
            alert_level=AlertLevel.INFO.value,
            decision_state=state.value,
            should_notify_driver=False,
            requires_acknowledgement=False,
            oled_headline=headline,
            oled_detail=explanation[:64],
            audio_cue_code="NONE",
            haptic_cue_code="NONE",
        )

    def evaluate(
        self,
        *,
        state: DecisionState,
        temporal: TemporalEvaluation,
        evidence: FusedEvidence,
        timestamp_iso: str,
        monotonic_sec: float,
    ) -> Tuple[AlertLevel, Optional[AlertRecord], HardwareAlertCue, bool]:
        """Update alert lifecycle for current decision state and return action summary."""
        suppressed = False
        now_m = float(monotonic_sec)

        # Determine target severity from current state + escalation criteria
        target_level = AlertLevel.INFO
        if state == DecisionState.HIGH_PRIORITY_REVIEW:
            target_level = AlertLevel.HIGH_PRIORITY
        elif state == DecisionState.FATIGUE_SUSPECTED:
            target_level = AlertLevel.WARNING
            # Check persistent/age-based escalation from WARNING -> HIGH_PRIORITY
            if self._active_alert is not None and self._active_alert.level == AlertLevel.WARNING:
                age = now_m - self._active_alert.monotonic_sec
                if (
                    temporal.consecutive_high >= self.config.escalation_consecutive_high
                    or (
                        self._active_alert.acknowledgement_status == AcknowledgementStatus.UNACKNOWLEDGED
                        and age >= self.config.escalation_age_sec
                        and temporal.consecutive_suspect >= self.config.escalation_consecutive_high
                    )
                ):
                    target_level = AlertLevel.HIGH_PRIORITY
        elif state in (DecisionState.SENSOR_UNAVAILABLE, DecisionState.INSUFFICIENT_DATA):
            if temporal.consecutive_system_failures >= self.config.system_alert_after_failures:
                target_level = AlertLevel.SYSTEM
            else:
                target_level = AlertLevel.INFO

        # Handle recovery back to INFO monitoring
        if target_level == AlertLevel.INFO:
            if (
                self._active_alert is not None
                and self.config.auto_resolve_on_recovery
                and state in (DecisionState.NORMAL_MONITORING, DecisionState.LIMITED_MONITORING)
            ):
                self._active_alert.acknowledgement_status = AcknowledgementStatus.RESOLVED
                self._active_alert.resolved_at_iso = timestamp_iso
                self._active_alert.updated_at_iso = timestamp_iso
                self._active_alert = None
            cue = self._build_hardware_cue(
                level=AlertLevel.INFO,
                state=state,
                active=self._active_alert,
                explanation=evidence.explanation,
            )
            return AlertLevel.INFO, self.active_alert, cue, False

        # Active alert already exists
        if self._active_alert is not None:
            curr = self._active_alert
            curr.updated_at_iso = timestamp_iso
            curr.decision_state = state
            curr.contributing_modalities = list(evidence.contributing_modalities)
            curr.reason = evidence.explanation

            # Severity escalation (never suppressed by lower-level cooldown)
            if _SEVERITY_RANK[target_level] > _SEVERITY_RANK[curr.level]:
                curr.escalated_from = curr.level.value
                curr.level = target_level
                curr.acknowledgement_status = AcknowledgementStatus.UNACKNOWLEDGED
                curr.occurrence_count += 1
                self._last_alert_monotonic_by_level[target_level] = now_m
            else:
                # Duplicate of same or lower severity while active -> suppress new alert creation
                curr.suppressed_duplicates += 1
                suppressed = True

            cue = self._build_hardware_cue(
                level=curr.level, state=state, active=curr, explanation=evidence.explanation
            )
            return curr.level, self.active_alert, cue, suppressed

        # No active alert: check cooldown before creating a new alert at target_level
        if self._in_cooldown(target_level, now_m):
            suppressed = True
            cue = self._build_hardware_cue(
                level=AlertLevel.INFO,
                state=state,
                active=None,
                explanation=f"{target_level.value} alert suppressed during cooldown",
            )
            return AlertLevel.INFO, None, cue, suppressed

        new_alert = AlertRecord(
            alert_id=f"alert-{uuid.uuid4().hex[:10]}",
            session_id=self.session_id,
            created_at_iso=timestamp_iso,
            updated_at_iso=timestamp_iso,
            monotonic_sec=now_m,
            level=target_level,
            decision_state=state,
            reason=evidence.explanation,
            contributing_modalities=list(evidence.contributing_modalities),
        )
        self._active_alert = new_alert
        self._history.append(new_alert)
        self._last_alert_monotonic_by_level[target_level] = now_m
        cue = self._build_hardware_cue(
            level=target_level, state=state, active=new_alert, explanation=evidence.explanation
        )
        return target_level, self.active_alert, cue, False
