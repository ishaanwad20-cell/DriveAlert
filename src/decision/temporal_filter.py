"""Timestamp-driven exponential smoothing, persistence, and hysteresis for Module 7."""

from typing import Optional, Tuple

from src.decision.config import TemporalFilterConfig
from src.decision.types import DecisionState, FusedEvidence, QualityAssessment, TemporalEvaluation


class TemporalFilter:
    """Prevents single-window false triggers and stabilizes state transitions over time."""

    def __init__(self, config: TemporalFilterConfig) -> None:
        self.config = config
        self.reset()

    def reset(self) -> None:
        """Reset all temporal accumulators and state history."""
        self._current_state: DecisionState = DecisionState.NORMAL_MONITORING
        self._state_entered_monotonic: Optional[float] = None
        self._last_valid_monotonic: Optional[float] = None
        self._smoothed_prob: Optional[float] = None
        self._smoothed_margin: Optional[float] = None
        self._consecutive_suspect: int = 0
        self._consecutive_high: int = 0
        self._consecutive_recovery: int = 0
        self._consecutive_system_failures: int = 0

    @property
    def current_state(self) -> DecisionState:
        return self._current_state

    def update(
        self,
        *,
        monotonic_sec: float,
        quality: QualityAssessment,
        evidence: FusedEvidence,
    ) -> Tuple[DecisionState, TemporalEvaluation]:
        """Advance temporal state from a non-duplicate, in-order quality assessment."""
        cfg = self.config
        prev_state = self._current_state
        if self._state_entered_monotonic is None:
            self._state_entered_monotonic = float(monotonic_sec)

        gap_reset = False

        if not quality.accepted or not evidence.evidence_available:
            self._consecutive_system_failures += 1
            if quality.stale:
                self._smoothed_prob = None
                self._smoothed_margin = None
                self._consecutive_suspect = 0
                self._consecutive_high = 0
                self._consecutive_recovery = 0
            next_state = (
                DecisionState.SENSOR_UNAVAILABLE
                if quality.system_issue_type == "SENSOR_UNAVAILABLE"
                else DecisionState.INSUFFICIENT_DATA
            )
            state_changed = next_state != prev_state
            if state_changed:
                self._current_state = next_state
                self._state_entered_monotonic = float(monotonic_sec)
            time_in_state = max(0.0, float(monotonic_sec) - self._state_entered_monotonic)
            return next_state, TemporalEvaluation(
                smoothed_probability=self._smoothed_prob,
                smoothed_margin=self._smoothed_margin,
                consecutive_suspect=self._consecutive_suspect,
                consecutive_high=self._consecutive_high,
                consecutive_recovery=self._consecutive_recovery,
                consecutive_system_failures=self._consecutive_system_failures,
                time_in_current_state_sec=time_in_state,
                gap_reset_triggered=gap_reset,
                state_changed=state_changed,
            )

        # Valid prediction arrived: reset system-failure counter and check inter-window gap
        self._consecutive_system_failures = 0
        if self._last_valid_monotonic is not None:
            dt = float(monotonic_sec) - self._last_valid_monotonic
            if dt > cfg.max_gap_sec:
                gap_reset = True
                self._smoothed_prob = None
                self._smoothed_margin = None
                self._consecutive_suspect = 0
                self._consecutive_high = 0
                self._consecutive_recovery = 0
        self._last_valid_monotonic = float(monotonic_sec)

        alpha = float(cfg.ema_alpha)
        baseline_ok_state = (
            DecisionState.LIMITED_MONITORING
            if evidence.unavailable_modalities
            else DecisionState.NORMAL_MONITORING
        )

        # Evaluate probability or decision margin strictly using matching threshold set
        if evidence.evidence_kind == "calibrated_probability" and evidence.fused_probability is not None:
            raw_p = float(evidence.fused_probability)
            self._smoothed_prob = (
                raw_p if self._smoothed_prob is None else (alpha * raw_p + (1.0 - alpha) * self._smoothed_prob)
            )
            self._smoothed_margin = None
            val = self._smoothed_prob
            is_high = val >= cfg.high_prob_threshold
            is_suspect = val >= cfg.suspect_prob_threshold
            is_recovered = val <= cfg.recovery_prob_threshold
        else:
            raw_m = float(evidence.fused_margin or 0.0)
            self._smoothed_margin = (
                raw_m
                if self._smoothed_margin is None
                else (alpha * raw_m + (1.0 - alpha) * self._smoothed_margin)
            )
            self._smoothed_prob = None
            val = self._smoothed_margin
            is_high = val >= cfg.high_margin_threshold
            is_suspect = val >= cfg.suspect_margin_threshold
            is_recovered = val <= cfg.recovery_margin_threshold

        if is_high:
            self._consecutive_high += 1
            self._consecutive_suspect += 1
            self._consecutive_recovery = 0
        elif is_suspect:
            self._consecutive_high = 0
            self._consecutive_suspect += 1
            self._consecutive_recovery = 0
        elif is_recovered:
            self._consecutive_high = 0
            self._consecutive_suspect = 0
            self._consecutive_recovery += 1
        else:
            # Hysteresis zone between recovery and suspect thresholds: clear active buildup
            # slowly without prematurely flipping recovery state
            self._consecutive_high = 0
            self._consecutive_recovery = 0

        # State transition with persistence & hysteresis
        in_fatigue_state = prev_state in (
            DecisionState.FATIGUE_SUSPECTED,
            DecisionState.HIGH_PRIORITY_REVIEW,
        )

        if self._consecutive_high >= cfg.min_consecutive_high:
            next_state = DecisionState.HIGH_PRIORITY_REVIEW
        elif self._consecutive_suspect >= cfg.min_consecutive_suspect:
            if prev_state == DecisionState.HIGH_PRIORITY_REVIEW and not is_recovered:
                next_state = DecisionState.HIGH_PRIORITY_REVIEW
            else:
                next_state = DecisionState.FATIGUE_SUSPECTED
        elif in_fatigue_state:
            if self._consecutive_recovery >= cfg.min_consecutive_recovery:
                next_state = baseline_ok_state
            else:
                next_state = prev_state
        else:
            next_state = baseline_ok_state

        state_changed = next_state != prev_state
        if state_changed:
            self._current_state = next_state
            self._state_entered_monotonic = float(monotonic_sec)

        time_in_state = max(0.0, float(monotonic_sec) - self._state_entered_monotonic)
        return next_state, TemporalEvaluation(
            smoothed_probability=self._smoothed_prob,
            smoothed_margin=self._smoothed_margin,
            consecutive_suspect=self._consecutive_suspect,
            consecutive_high=self._consecutive_high,
            consecutive_recovery=self._consecutive_recovery,
            consecutive_system_failures=self._consecutive_system_failures,
            time_in_current_state_sec=time_in_state,
            gap_reset_triggered=gap_reset,
            state_changed=state_changed,
        )
