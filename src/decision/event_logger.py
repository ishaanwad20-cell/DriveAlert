"""Structured JSONL event and alert audit logger for Module 7."""

import json
from pathlib import Path
import threading
from typing import Optional

from src.decision.config import EventLoggingConfig
from src.decision.types import DecisionEvent, DecisionState


class DecisionEventLogger:
    """Thread-safe JSONL writer storing compact decision events without raw sensor dumps."""

    def __init__(self, config: EventLoggingConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._path: Optional[Path] = (
            Path(config.output_jsonl_path)
            if (config.enabled and config.output_jsonl_path)
            else None
        )
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)

    def log_event(self, event: DecisionEvent) -> None:
        """Append one compact DecisionEvent JSON line if logging is enabled."""
        if self._path is None:
            return
        if not self.config.log_insufficient_events and event.decision_state in (
            DecisionState.INSUFFICIENT_DATA,
            DecisionState.SENSOR_UNAVAILABLE,
        ):
            return

        record = {
            "event_id": event.event_id,
            "session_id": event.session_id,
            "timestamp": event.timestamp,
            "monotonic_sec": event.monotonic_sec,
            "window_id": event.window_id,
            "window_index": event.window_index,
            "decision_state": event.decision_state.value,
            "alert_level": event.alert_level.value,
            "explanation": event.explanation,
            "contributing_modalities": list(event.contributing_modalities),
            "signal_quality": dict(event.signal_quality),
            "model_outputs": dict(event.model_outputs),
            "acknowledgement_status": event.acknowledgement_status.value,
            "suppressed_alert_by_cooldown": event.suppressed_alert_by_cooldown,
            "active_alert_id": event.active_alert.alert_id if event.active_alert else None,
        }
        line = json.dumps(record) + "\n"
        with self._lock:
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line)
