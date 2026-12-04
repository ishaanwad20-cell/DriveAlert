"""Main thread-safe Module 7 Fatigue Decision Engine orchestrator."""

from datetime import datetime, timezone
import logging
import threading
from typing import Any, Callable, Dict, List, Optional, Union
import uuid

from src.decision.alert_manager import AlertManager
from src.decision.config import DecisionConfig, load_decision_config
from src.decision.event_logger import DecisionEventLogger
from src.decision.fusion import EvidenceFusion
from src.decision.quality_gate import QualityGate
from src.decision.temporal_filter import TemporalFilter
from src.decision.types import (
    AcknowledgementStatus,
    AlertLevel,
    AlertRecord,
    DecisionEvent,
    DecisionState,
    FusedEvidence,
    HardwareAlertCue,
    TemporalEvaluation,
)
from src.realtime.types import RealtimePredictionOutput

logger = logging.getLogger(__name__)

DecisionEventCallback = Callable[[DecisionEvent], None]


class FatigueDecisionEngine:
    """Evaluates Module 6 real-time predictions with quality gating, fusion, smoothing, and alerts."""

    def __init__(
        self,
        config: Optional[Union[DecisionConfig, str]] = None,
        *,
        session_id: Optional[str] = None,
        on_decision: Optional[DecisionEventCallback] = None,
    ) -> None:
        if isinstance(config, str):
            self.config = load_decision_config(config)
        elif config is not None:
            self.config = config
        else:
            self.config = load_decision_config()

        self.session_id = session_id or f"{self.config.logging.session_prefix}-{uuid.uuid4().hex[:8]}"
        self.quality_gate = QualityGate(self.config.quality_gate)
        self.fusion = EvidenceFusion(self.config.fusion)
        self.temporal_filter = TemporalFilter(self.config.temporal_filter)
        self.alert_manager = AlertManager(self.config.alert_manager, session_id=self.session_id)
        self.event_logger = DecisionEventLogger(self.config.logging)

        self._lock = threading.RLock()
        self._last_monotonic_sec: Optional[float] = None
        self._last_window_id: Optional[str] = None
        self._latest_event: Optional[DecisionEvent] = None
        self._history: List[DecisionEvent] = []
        self._callbacks: List[DecisionEventCallback] = []
        if on_decision is not None:
            self._callbacks.append(on_decision)

    def register_callback(self, callback: DecisionEventCallback) -> None:
        """Register downstream listener (UI monitor or future Module 8 interface)."""
        with self._lock:
            self._callbacks.append(callback)

    def acknowledge_active_alert(self, actor: str = "operator") -> Optional[AlertRecord]:
        """Mark active alert as acknowledged by human operator/driver."""
        with self._lock:
            now_iso = datetime.now(timezone.utc).isoformat()
            ack = self.alert_manager.acknowledge_active_alert(
                acknowledged_by=actor, timestamp_iso=now_iso
            )
            if self._latest_event is not None and ack is not None:
                self._latest_event.acknowledgement_status = ack.acknowledgement_status
                self._latest_event.active_alert = ack
            return ack

    def get_latest_event(self) -> Optional[DecisionEvent]:
        """Return latest processed DecisionEvent cleanly."""
        with self._lock:
            return self._latest_event

    def get_history(self) -> List[DecisionEvent]:
        """Return shallow copy of processed DecisionEvents."""
        with self._lock:
            return list(self._history)

    def get_monitor_summary(self) -> Optional[Dict[str, Any]]:
        """Return compact telemetry fields for optional Module 6 dashboard rendering."""
        with self._lock:
            ev = self._latest_event
            if ev is None:
                return None
            history = self.alert_manager.alert_history
            last_alert_reason = (
                ev.active_alert.reason
                if ev.active_alert is not None
                else (history[-1].reason if history else "None raised")
            )
            return {
                "decision_state": ev.decision_state.value,
                "alert_level": ev.alert_level.value,
                "contributing_modalities": list(ev.contributing_modalities),
                "camera_status": ev.signal_quality.get("camera_status"),
                "ecg_status": ev.signal_quality.get("ecg_status"),
                "time_in_current_state_sec": round(ev.temporal.time_in_current_state_sec, 1),
                "last_alert_explanation": last_alert_reason,
                "acknowledgement_status": ev.acknowledgement_status.value,
            }

    def process_prediction(
        self,
        output: RealtimePredictionOutput,
        *,
        now_monotonic_sec: Optional[float] = None,
    ) -> DecisionEvent:
        """Run quality gating, multimodal fusion, temporal filter, and alert lifecycle."""
        with self._lock:
            qual = self.quality_gate.assess(
                output,
                now_monotonic_sec=now_monotonic_sec,
                last_monotonic_sec=self._last_monotonic_sec,
                last_window_id=self._last_window_id,
                duplicate_eps_sec=self.config.temporal_filter.duplicate_timestamp_eps_sec,
            )

            model_outputs_snapshot = {
                "model_id": output.model_id,
                "model_version": output.model_version,
                "task": (output.prediction or {}).get("task"),
                "class": (output.prediction or {}).get("class"),
                "label": (output.prediction or {}).get("label"),
                "positive_probability": (output.prediction or {}).get("positive_probability"),
                "decision_margin": (output.prediction or {}).get("decision_margin"),
                "upstream_status": output.status.value,
            }
            sig_qual_snapshot = {
                "camera_status": qual.vision_health,
                "ecg_status": qual.ecg_health,
                "vision_usable": qual.vision_usable,
                "ecg_usable": qual.ecg_usable,
                "face_detection_pct": (output.quality or {}).get("face_detection_pct"),
                "valid_rr_count": (output.quality or {}).get("valid_rr_count"),
                "ecg_flatline": (output.quality or {}).get("ecg_flatline"),
            }

            # Protect temporal filter & alerts from out-of-order / duplicate callbacks
            if qual.out_of_order or qual.duplicate:
                curr_state = self.temporal_filter.current_state
                curr_alert = self.alert_manager.active_alert
                kind = "out-of-order" if qual.out_of_order else "duplicate"
                expl = f"Ignored {kind} window '{output.window_id}' ({'; '.join(qual.reasons)})."
                empty_evidence = FusedEvidence(
                    task=str((output.prediction or {}).get("task", "unknown")),
                    model_id=output.model_id,
                    evidence_available=False,
                    evidence_kind="none",
                    fused_probability=None,
                    fused_margin=None,
                    contributing_modalities=[],
                    unavailable_modalities=[],
                    degraded_modalities=[],
                    modality_agreement="unavailable",
                    explanation=expl,
                )
                prev_t = (
                    self._latest_event.temporal
                    if self._latest_event is not None
                    else TemporalEvaluation(None, None, 0, 0, 0, 0, 0.0, False, False)
                )
                lvl = curr_alert.level if curr_alert else AlertLevel.INFO
                ack = curr_alert.acknowledgement_status if curr_alert else AcknowledgementStatus.RESOLVED
                event = DecisionEvent(
                    event_id=f"evt-{uuid.uuid4().hex[:12]}",
                    session_id=self.session_id,
                    timestamp=output.timestamp,
                    monotonic_sec=float(output.monotonic_sec),
                    window_id=output.window_id,
                    window_index=output.window_index,
                    decision_state=curr_state,
                    alert_level=lvl,
                    explanation=expl,
                    contributing_modalities=[],
                    signal_quality=sig_qual_snapshot,
                    model_outputs=model_outputs_snapshot,
                    fused_evidence=empty_evidence,
                    temporal=prev_t,
                    active_alert=curr_alert,
                    hardware_cue=HardwareAlertCue(
                        alert_id=curr_alert.alert_id if curr_alert else None,
                        alert_level=lvl.value,
                        decision_state=curr_state.value,
                        should_notify_driver=False,
                        requires_acknowledgement=False,
                        oled_headline=curr_state.value.replace("_", " ")[:16],
                        oled_detail=expl[:64],
                        audio_cue_code="NONE",
                        haptic_cue_code="NONE",
                    ),
                    acknowledgement_status=ack,
                    suppressed_alert_by_cooldown=True,
                )
                self.event_logger.log_event(event)
                return event

            # Record monotonic watermark for valid chronological progression
            self._last_monotonic_sec = float(output.monotonic_sec)
            self._last_window_id = output.window_id

            evidence = self.fusion.fuse(output, qual)
            dec_state, temporal = self.temporal_filter.update(
                monotonic_sec=float(output.monotonic_sec),
                quality=qual,
                evidence=evidence,
            )
            alert_level, active_alert, cue, suppressed = self.alert_manager.evaluate(
                state=dec_state,
                temporal=temporal,
                evidence=evidence,
                timestamp_iso=output.timestamp,
                monotonic_sec=float(output.monotonic_sec),
            )
            ack_status = (
                active_alert.acknowledgement_status
                if active_alert is not None
                else AcknowledgementStatus.RESOLVED
            )

            event = DecisionEvent(
                event_id=f"evt-{uuid.uuid4().hex[:12]}",
                session_id=self.session_id,
                timestamp=output.timestamp,
                monotonic_sec=float(output.monotonic_sec),
                window_id=output.window_id,
                window_index=output.window_index,
                decision_state=dec_state,
                alert_level=alert_level,
                explanation=evidence.explanation,
                contributing_modalities=list(evidence.contributing_modalities),
                signal_quality=sig_qual_snapshot,
                model_outputs=model_outputs_snapshot,
                fused_evidence=evidence,
                temporal=temporal,
                active_alert=active_alert,
                hardware_cue=cue,
                acknowledgement_status=ack_status,
                suppressed_alert_by_cooldown=suppressed,
            )
            self._latest_event = event
            self._history.append(event)
            self.event_logger.log_event(event)
            callbacks = list(self._callbacks)

        for cb in callbacks:
            try:
                cb(event)
            except Exception as exc:
                logger.warning("Module 7 decision callback raised exception: %s", exc)
        return event

    def as_callback(self) -> Callable[[RealtimePredictionOutput], None]:
        """Return a non-throwing callback adapter compatible with RealtimePipeline.register_callback."""

        def _handle(prediction: RealtimePredictionOutput) -> None:
            try:
                self.process_prediction(prediction)
            except Exception as exc:
                logger.exception("Module 7 decision engine failed safely inside callback: %s", exc)

        return _handle
