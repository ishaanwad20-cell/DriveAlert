"""Simulated multi-device fleet runner exercising the Module 9 backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import time
from typing import Any, Dict, List, Optional
import uuid

from src.backend.integrations import (
    BackendHTTPClient,
    decision_event_to_ingest_payload,
    device_health_to_heartbeat_payload,
    device_health_to_register_payload,
)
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
from src.embedded.device_status import (
    BatteryStatus,
    ConnectionState,
    DeviceHealthStatus,
)


LOGGER = logging.getLogger(__name__)


@dataclass
class FleetSimulationConfig:
    """Configuration for simulating multiple concurrent DriveAlert devices."""

    base_url: str = "http://127.0.0.1:8000"
    num_devices: int = 3
    cycles: int = 5
    interval_sec: float = 0.2
    simulate_disconnect_cycle: Optional[int] = 2
    simulate_fatigue_alert: bool = True
    seed_prefix: str = "sim"


@dataclass
class FleetSimulationSummary:
    """Summary metrics produced after a fleet simulation run completes."""

    driver_ids: List[str] = field(default_factory=list)
    device_ids: List[str] = field(default_factory=list)
    session_ids: List[str] = field(default_factory=list)
    events_sent: int = 0
    alerts_triggered: int = 0
    heartbeats_sent: int = 0


def build_simulated_decision_event(
    *,
    session_id: str,
    window_index: int,
    fatigue_mode: bool = False,
    lead_off: bool = False,
) -> DecisionEvent:
    """Construct a realistic Module 7 ``DecisionEvent`` for fleet simulation."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    mono_sec = round(time.monotonic(), 4)
    event_id = f"evt_{uuid.uuid4().hex[:12]}"
    window_id = f"win_{window_index:04d}"

    if lead_off:
        state = DecisionState.LIMITED_MONITORING
        level = AlertLevel.WARNING
        explanation = "ECG lead-off active; falling back to vision-only monitoring"
        modalities = ["VISION"]
        unavailable = ["ECG_HRV"]
        pos_prob = 0.42
        alert_id = f"alt_{uuid.uuid4().hex[:10]}"
        active_alert = AlertRecord(
            alert_id=alert_id,
            session_id=session_id,
            created_at_iso=now_iso,
            updated_at_iso=now_iso,
            monotonic_sec=mono_sec,
            level=level,
            decision_state=state,
            reason=explanation,
            contributing_modalities=modalities,
            acknowledgement_status=AcknowledgementStatus.UNACKNOWLEDGED,
        )
    elif fatigue_mode:
        state = DecisionState.FATIGUE_SUSPECTED
        level = AlertLevel.HIGH_PRIORITY
        explanation = (
            "Sustained elevated PERCLOS and blink slowdown corroborated across windows"
        )
        modalities = ["VISION", "ECG_HRV"]
        unavailable = []
        pos_prob = 0.84
        alert_id = f"alt_{uuid.uuid4().hex[:10]}"
        active_alert = AlertRecord(
            alert_id=alert_id,
            session_id=session_id,
            created_at_iso=now_iso,
            updated_at_iso=now_iso,
            monotonic_sec=mono_sec,
            level=level,
            decision_state=state,
            reason=explanation,
            contributing_modalities=modalities,
            acknowledgement_status=AcknowledgementStatus.UNACKNOWLEDGED,
        )
    else:
        state = DecisionState.NORMAL_MONITORING
        level = AlertLevel.INFO
        explanation = "Driver alert baseline within normal multimodal bounds"
        modalities = ["VISION", "ECG_HRV"]
        unavailable = []
        pos_prob = 0.14
        alert_id = None
        active_alert = None

    fused_evidence = FusedEvidence(
        task="kss_binary",
        model_id="kss_vision_logreg_v1",
        evidence_available=True,
        evidence_kind="calibrated_probability",
        fused_probability=pos_prob,
        fused_margin=round(pos_prob - 0.5, 4),
        contributing_modalities=modalities,
        unavailable_modalities=unavailable,
        degraded_modalities=[],
        modality_agreement=(
            "single_modality_only" if unavailable else "concordant_positive"
        ),
        explanation=explanation,
    )
    temporal = TemporalEvaluation(
        smoothed_probability=pos_prob,
        smoothed_margin=round(pos_prob - 0.5, 4),
        consecutive_suspect=2 if fatigue_mode else 0,
        consecutive_high=1 if fatigue_mode else 0,
        consecutive_recovery=0,
        consecutive_system_failures=1 if lead_off else 0,
        time_in_current_state_sec=5.0,
        gap_reset_triggered=False,
        state_changed=fatigue_mode or lead_off,
    )
    hardware_cue = HardwareAlertCue(
        alert_id=alert_id,
        alert_level=level.value,
        decision_state=state.value,
        should_notify_driver=active_alert is not None,
        requires_acknowledgement=fatigue_mode,
        oled_headline=state.value[:16],
        oled_detail=explanation[:32],
        audio_cue_code="DOUBLE_CHIME" if fatigue_mode else "NONE",
        haptic_cue_code="PERSISTENT_PULSE" if fatigue_mode else "NONE",
    )

    return DecisionEvent(
        event_id=event_id,
        session_id=session_id,
        timestamp=now_iso,
        monotonic_sec=mono_sec,
        window_id=window_id,
        window_index=window_index,
        decision_state=state,
        alert_level=level,
        explanation=explanation,
        contributing_modalities=modalities,
        signal_quality={
            "camera_status": "GOOD",
            "ecg_status": "LEAD_OFF" if lead_off else "GOOD",
            "vision_usable": True,
            "ecg_usable": not lead_off,
            "face_detection_pct": 98.5,
            "valid_rr_count": 0 if lead_off else 16,
            "ecg_flatline": lead_off,
        },
        model_outputs={
            "model_id": "kss_vision_logreg_v1",
            "model_version": "5.4.0",
            "task": "kss_binary",
            "class": 1 if fatigue_mode else 0,
            "label": "fatigued" if fatigue_mode else "alert",
            "positive_probability": pos_prob,
            "decision_margin": round(pos_prob - 0.5, 4),
            "upstream_status": "OK",
        },
        fused_evidence=fused_evidence,
        temporal=temporal,
        active_alert=active_alert,
        hardware_cue=hardware_cue,
        acknowledgement_status=AcknowledgementStatus.UNACKNOWLEDGED,
    )


def run_fleet_simulation(
    sim_cfg: FleetSimulationConfig,
    *,
    http_client: Optional[Any] = None,
) -> FleetSimulationSummary:
    """Run an end-to-end multi-device simulated fleet lifecycle against the backend."""
    run_tag = uuid.uuid4().hex[:6]
    client = BackendHTTPClient(base_url=sim_cfg.base_url, client=http_client)
    summary = FleetSimulationSummary()

    try:
        fleet_units: List[Dict[str, str]] = []
        for idx in range(sim_cfg.num_devices):
            driver_id = f"{sim_cfg.seed_prefix}_drv_{run_tag}_{idx + 1}"
            device_id = f"{sim_cfg.seed_prefix}_dev_{run_tag}_{idx + 1}"
            session_id = f"{sim_cfg.seed_prefix}_sess_{run_tag}_{idx + 1}"

            client.create_driver(
                {
                    "driver_id": driver_id,
                    "full_name": f"Simulated Driver {idx + 1}",
                    "employee_code": f"EMP-{run_tag.upper()}-{idx + 1:03d}",
                    "vehicle_id": f"TRUCK-{idx + 101}",
                    "shift_status": "DRIVING",
                    "current_monitoring_state": "IDLE",
                }
            )

            health = DeviceHealthStatus(
                device_id=device_id,
                is_simulated=True,
                connection_state=ConnectionState.CONNECTED,
                port_or_transport="sim://fleet-tcp",
                sampling_rate_hz=250.0,
                battery=BatteryStatus(
                    supported=True, voltage_v=4.08, percent=92.0 - idx * 4
                ),
            )
            client.register_device(
                device_health_to_register_payload(
                    health, assigned_driver_id=driver_id, firmware_version="0.9.0-sim"
                )
            )
            client.start_session(
                {
                    "session_id": session_id,
                    "driver_id": driver_id,
                    "device_id": device_id,
                    "metadata_json": {"simulation_run": run_tag},
                }
            )

            summary.driver_ids.append(driver_id)
            summary.device_ids.append(device_id)
            summary.session_ids.append(session_id)
            fleet_units.append(
                {
                    "driver_id": driver_id,
                    "device_id": device_id,
                    "session_id": session_id,
                }
            )

        for cycle in range(sim_cfg.cycles):
            for idx, unit in enumerate(fleet_units):
                if (
                    sim_cfg.simulate_disconnect_cycle is not None
                    and idx == len(fleet_units) - 1
                    and cycle == sim_cfg.simulate_disconnect_cycle
                ):
                    disconnect_health = DeviceHealthStatus(
                        device_id=unit["device_id"],
                        is_simulated=True,
                        connection_state=ConnectionState.DISCONNECTED,
                        port_or_transport="sim://fleet-tcp",
                        last_heartbeat_iso=datetime.now(timezone.utc).isoformat(),
                    )
                    client.send_heartbeat(
                        unit["device_id"],
                        device_health_to_heartbeat_payload(disconnect_health),
                    )
                    summary.heartbeats_sent += 1
                    continue

                if (
                    sim_cfg.simulate_disconnect_cycle is not None
                    and idx == len(fleet_units) - 1
                    and cycle == sim_cfg.simulate_disconnect_cycle + 1
                ):
                    reconnect_health = DeviceHealthStatus(
                        device_id=unit["device_id"],
                        is_simulated=True,
                        connection_state=ConnectionState.CONNECTED,
                        port_or_transport="sim://fleet-tcp",
                        last_heartbeat_iso=datetime.now(timezone.utc).isoformat(),
                        battery=BatteryStatus(supported=True, voltage_v=4.02, percent=86.0),
                    )
                    client.send_heartbeat(
                        unit["device_id"],
                        device_health_to_heartbeat_payload(reconnect_health),
                    )
                    summary.heartbeats_sent += 1

                fatigue_mode = (
                    sim_cfg.simulate_fatigue_alert
                    and idx == 0
                    and cycle == max(0, sim_cfg.cycles - 2)
                )
                lead_off = (
                    sim_cfg.num_devices > 1
                    and idx == 1
                    and cycle == max(0, sim_cfg.cycles - 1)
                )

                event = build_simulated_decision_event(
                    session_id=unit["session_id"],
                    window_index=cycle,
                    fatigue_mode=fatigue_mode,
                    lead_off=lead_off,
                )
                ingest_resp = client.post_monitoring_event(
                    decision_event_to_ingest_payload(
                        event,
                        driver_id=unit["driver_id"],
                        device_id=unit["device_id"],
                    )
                )
                summary.events_sent += 1
                if ingest_resp.get("alert") is not None:
                    summary.alerts_triggered += 1

            if sim_cfg.interval_sec > 0 and cycle < sim_cfg.cycles - 1:
                time.sleep(sim_cfg.interval_sec)

        for unit in fleet_units:
            client.end_session(
                unit["session_id"],
                {"status": "ENDED", "summary_notes": "Simulated fleet shift completed"},
            )
    finally:
        client.close()

    return summary
