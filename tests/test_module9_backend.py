"""Tests for DriveAlert Module 9 centralized fleet backend and integrations."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.backend.config import (
    BackendConfig,
    DatabaseConfig,
    MonitoringAPIConfig,
    ServerConfig,
    WebSocketConfig,
)
from src.backend.integrations import (
    BackendHTTPClient,
    BackendTelemetryPublisher,
    device_health_to_heartbeat_payload,
    device_health_to_register_payload,
)
from src.backend.main import create_app
from src.backend.simulator.fleet_simulator import (
    FleetSimulationConfig,
    run_fleet_simulation,
)
from src.decision.engine import FatigueDecisionEngine
from src.embedded.device_manager import EmbeddedDeviceManager
from src.realtime.types import PipelineStatus, RealtimePredictionOutput


def _make_test_app(
    db_path: str,
    *,
    heartbeat_interval_sec: float = 20.0,
    stale_connection_sec: float = 65.0,
    max_pending_events: int = 100,
):
    cfg = BackendConfig(
        server=ServerConfig(
            host="127.0.0.1",
            port=8000,
            cors_origins=["http://localhost:3000"],
        ),
        database=DatabaseConfig(url=f"sqlite:///{db_path}", echo=False),
        websocket=WebSocketConfig(
            heartbeat_interval_sec=heartbeat_interval_sec,
            stale_connection_sec=stale_connection_sec,
            client_send_timeout_sec=1.0,
            max_pending_events=max_pending_events,
        ),
        monitoring=MonitoringAPIConfig(default_page_size=10, max_page_size=50),
    )
    return create_app(cfg)


def _receive_matching(ws, expected_types, max_reads: int = 12):
    """Read WebSocket JSON messages until one of ``expected_types`` arrives."""
    for _ in range(max_reads):
        msg = ws.receive_json()
        if msg.get("event_type") in expected_types:
            return msg
    raise AssertionError(
        f"Did not receive event in {expected_types} within {max_reads} frames"
    )


class TestModule9Backend(unittest.TestCase):
    """Comprehensive verification for Module 9 REST, DB, Auth, WS, and adapters."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._db_path = os.path.join(self._tmpdir.name, "test_fleet.db")
        self.app = _make_test_app(self._db_path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_health_driver_device_and_session_lifecycle(self) -> None:
        with TestClient(self.app) as client:
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            body = health.json()
            self.assertEqual(body["status"], "ok")
            self.assertEqual(body["database_status"], "ok")
            self.assertTrue(body["timestamp"].endswith("+00:00") or body["timestamp"].endswith("Z"))

            # Create driver
            drv_resp = client.post(
                "/api/drivers",
                json={
                    "driver_id": "drv_001",
                    "full_name": "Aarav Mehta",
                    "employee_code": "EMP-101",
                    "phone": "+91-90000-00001",
                    "vehicle_id": "MH-12-TRK-01",
                    "shift_status": "ON_DUTY",
                },
            )
            self.assertEqual(drv_resp.status_code, 201)
            self.assertEqual(drv_resp.json()["employee_code"], "EMP-101")

            # Unique employee_code rejected cleanly
            dup_resp = client.post(
                "/api/drivers",
                json={
                    "full_name": "Duplicate Employee",
                    "employee_code": "EMP-101",
                },
            )
            self.assertEqual(dup_resp.status_code, 409)

            # Update driver
            patch_resp = client.patch(
                "/api/drivers/drv_001",
                json={"shift_status": "DRIVING", "vehicle_id": "MH-12-TRK-99"},
            )
            self.assertEqual(patch_resp.status_code, 200)
            self.assertEqual(patch_resp.json()["shift_status"], "DRIVING")
            self.assertEqual(patch_resp.json()["vehicle_id"], "MH-12-TRK-99")

            # Missing driver returns 404
            self.assertEqual(client.get("/api/drivers/does_not_exist").status_code, 404)

            # Register device and update assignment/heartbeat
            dev_resp = client.post(
                "/api/devices/register",
                json={
                    "device_id": "dev_sim_01",
                    "device_type": "SIMULATED",
                    "firmware_version": "0.9.0",
                    "transport": "sim://uart",
                    "is_simulated": True,
                    "battery_percent": 94.0,
                    "battery_voltage": 4.12,
                },
            )
            self.assertEqual(dev_resp.status_code, 201)
            self.assertEqual(dev_resp.json()["connection_status"], "CONNECTED")

            assign_resp = client.patch(
                "/api/devices/dev_sim_01/assignment",
                json={"driver_id": "drv_001"},
            )
            self.assertEqual(assign_resp.status_code, 200)
            self.assertEqual(assign_resp.json()["assigned_driver_id"], "drv_001")

            hb_resp = client.post(
                "/api/devices/dev_sim_01/heartbeat",
                json={
                    "connection_status": "CONNECTED",
                    "lead_off_active": True,
                    "battery_percent": 89.5,
                },
            )
            self.assertEqual(hb_resp.status_code, 200)
            self.assertTrue(hb_resp.json()["lead_off_active"])
            self.assertAlmostEqual(hb_resp.json()["battery_percent"], 89.5)

            # Start & end session + invalid references
            bad_sess = client.post(
                "/api/sessions/start",
                json={"driver_id": "missing_drv", "device_id": "dev_sim_01"},
            )
            self.assertEqual(bad_sess.status_code, 404)

            sess_resp = client.post(
                "/api/sessions/start",
                json={
                    "session_id": "sess_101",
                    "driver_id": "drv_001",
                    "device_id": "dev_sim_01",
                },
            )
            self.assertEqual(sess_resp.status_code, 201)
            self.assertEqual(sess_resp.json()["status"], "ACTIVE")

            end_resp = client.post(
                "/api/sessions/sess_101/end",
                json={"status": "ENDED", "summary_notes": "Completed shift"},
            )
            self.assertEqual(end_resp.status_code, 200)
            self.assertEqual(end_resp.json()["status"], "ENDED")
            self.assertIsNotNone(end_resp.json()["ended_at"])

            # Double ending returns conflict
            self.assertEqual(
                client.post("/api/sessions/sess_101/end", json={}).status_code, 409
            )

    def test_event_idempotency_raw_media_rejection_and_alert_auth(self) -> None:
        with TestClient(self.app) as client:
            client.post(
                "/api/drivers",
                json={
                    "driver_id": "drv_a",
                    "full_name": "Priya Sharma",
                    "employee_code": "EMP-201",
                },
            )
            client.post(
                "/api/devices/register",
                json={
                    "device_id": "dev_a",
                    "device_type": "ESP32",
                    "assigned_driver_id": "drv_a",
                    "is_simulated": False,
                },
            )
            client.post(
                "/api/sessions/start",
                json={
                    "session_id": "sess_a",
                    "driver_id": "drv_a",
                    "device_id": "dev_a",
                },
            )

            # Unknown session rejected cleanly
            unknown_ev = client.post(
                "/api/monitoring/events",
                json={
                    "event_id": "evt_missing_sess",
                    "session_id": "nonexistent_session",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "decision_state": "NORMAL_MONITORING",
                    "alert_level": "INFO",
                },
            )
            self.assertEqual(unknown_ev.status_code, 404)

            # Raw ECG/frame blobs rejected by schema validation
            raw_blob_ev = client.post(
                "/api/monitoring/events",
                json={
                    "event_id": "evt_raw_blob",
                    "session_id": "sess_a",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "decision_state": "NORMAL_MONITORING",
                    "alert_level": "INFO",
                    "signal_quality": {"raw_ecg_samples": [1, 2, 3]},
                },
            )
            self.assertEqual(raw_blob_ev.status_code, 422)

            # Normal INFO event creates NO alert
            info_ev = client.post(
                "/api/monitoring/events",
                json={
                    "event_id": "evt_info_1",
                    "session_id": "sess_a",
                    "device_id": "dev_a",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "window_id": "win_0001",
                    "window_index": 0,
                    "decision_state": "NORMAL_MONITORING",
                    "alert_level": "INFO",
                    "explanation": "Normal monitoring baseline",
                    "contributing_modalities": ["VISION", "ECG_HRV"],
                },
            )
            self.assertEqual(info_ev.status_code, 201)
            self.assertFalse(info_ev.json()["deduplicated"])
            self.assertIsNone(info_ev.json()["alert"])

            # High priority fatigue event creates an alert
            alert_payload = {
                "event_id": "evt_fatigue_1",
                "session_id": "sess_a",
                "device_id": "dev_a",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "window_id": "win_0002",
                "window_index": 1,
                "decision_state": "FATIGUE_SUSPECTED",
                "alert_level": "HIGH_PRIORITY",
                "explanation": "Sustained elevated PERCLOS across consecutive windows",
                "contributing_modalities": ["VISION", "ECG_HRV"],
                "signal_quality": {"vision_usable": True, "ecg_usable": True},
                "model_outputs": {"positive_probability": 0.87, "class": 1},
            }
            first = client.post("/api/monitoring/events", json=alert_payload)
            self.assertEqual(first.status_code, 201)
            self.assertFalse(first.json()["deduplicated"])
            created_alert = first.json()["alert"]
            self.assertIsNotNone(created_alert)
            alert_id = created_alert["alert_id"]
            self.assertEqual(created_alert["acknowledgement_status"], "UNACKNOWLEDGED")

            # Duplicate event_id is idempotent and does not duplicate events or alerts
            second = client.post("/api/monitoring/events", json=alert_payload)
            self.assertEqual(second.status_code, 200)
            self.assertTrue(second.json()["deduplicated"])
            self.assertEqual(second.json()["alert"]["alert_id"], alert_id)

            all_events = client.get("/api/monitoring/events?limit=10&offset=0").json()
            self.assertEqual(all_events["total"], 2)
            all_alerts = client.get("/api/alerts").json()
            self.assertEqual(all_alerts["total"], 1)

            # Untrusted device or missing manager auth MUST be blocked (403)
            no_auth = client.post(
                f"/api/alerts/{alert_id}/acknowledge",
                json={"actor_id": "spoof_device"},
            )
            self.assertEqual(no_auth.status_code, 403)

            device_auth = client.post(
                f"/api/alerts/{alert_id}/resolve",
                headers={"X-Client-Role": "device"},
                json={"actor_id": "dev_a"},
            )
            self.assertEqual(device_auth.status_code, 403)

            # Configured manager token enforces valid Bearer token
            with patch.dict(os.environ, {"DRIVEALERT_MANAGER_TOKEN": "fleet-secret-99"}):
                wrong_tok = client.post(
                    f"/api/alerts/{alert_id}/acknowledge",
                    headers={"Authorization": "Bearer wrong-token"},
                    json={"actor_id": "mgr_01"},
                )
                self.assertEqual(wrong_tok.status_code, 403)

                ack_ok = client.post(
                    f"/api/alerts/{alert_id}/acknowledge",
                    headers={"Authorization": "Bearer fleet-secret-99"},
                    json={"actor_id": "mgr_01", "notes": "Calling driver via radio"},
                )
                self.assertEqual(ack_ok.status_code, 200)
                self.assertEqual(ack_ok.json()["acknowledgement_status"], "ACKNOWLEDGED")
                self.assertEqual(ack_ok.json()["acknowledged_by"], "mgr_01")

                res_ok = client.post(
                    f"/api/alerts/{alert_id}/resolve",
                    headers={"Authorization": "Bearer fleet-secret-99"},
                    json={"actor_id": "mgr_01", "notes": "Driver pulled over at rest stop"},
                )
                self.assertEqual(res_ok.status_code, 200)
                self.assertEqual(res_ok.json()["acknowledgement_status"], "RESOLVED")
                self.assertEqual(res_ok.json()["resolved_by"], "mgr_01")

                # Cannot acknowledge or re-resolve an already resolved alert
                ack_after_res = client.post(
                    f"/api/alerts/{alert_id}/acknowledge",
                    headers={"Authorization": "Bearer fleet-secret-99"},
                    json={"actor_id": "mgr_01"},
                )
                self.assertEqual(ack_after_res.status_code, 409)

    def test_websocket_multiclient_broadcast_and_failure_isolation(self) -> None:
        with TestClient(self.app) as client:
            client.post(
                "/api/drivers",
                json={
                    "driver_id": "drv_ws",
                    "full_name": "WS Driver",
                    "employee_code": "EMP-WS-1",
                },
            )

            with client.websocket_connect("/ws/fleet") as ws1:
                with client.websocket_connect("/ws/fleet") as ws2:
                    # Heartbeat ping/pong check
                    ws1.send_text("ping")
                    pong = _receive_matching(ws1, {"pong"})
                    self.assertEqual(pong["event_type"], "pong")

                    # Register device -> device_connected on both clients
                    client.post(
                        "/api/devices/register",
                        json={
                            "device_id": "dev_ws",
                            "device_type": "SIMULATED",
                            "assigned_driver_id": "drv_ws",
                        },
                    )
                    m1 = _receive_matching(ws1, {"device_connected"})
                    m2 = _receive_matching(ws2, {"device_connected"})
                    self.assertEqual(m1["data"]["device_id"], "dev_ws")
                    self.assertEqual(m2["data"]["device_id"], "dev_ws")

                    # Start session -> session_started + driver_status_updated
                    client.post(
                        "/api/sessions/start",
                        json={
                            "session_id": "sess_ws",
                            "driver_id": "drv_ws",
                            "device_id": "dev_ws",
                        },
                    )
                    self.assertEqual(
                        _receive_matching(ws1, {"session_started"})["data"]["session_id"],
                        "sess_ws",
                    )
                    self.assertEqual(
                        _receive_matching(ws2, {"session_started"})["data"]["session_id"],
                        "sess_ws",
                    )

                    # Fatigue event -> monitoring_event & fatigue_alert_created
                    alert_resp = client.post(
                        "/api/monitoring/events",
                        json={
                            "event_id": "evt_ws_alert",
                            "session_id": "sess_ws",
                            "device_id": "dev_ws",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "decision_state": "HIGH_PRIORITY_REVIEW",
                            "alert_level": "HIGH_PRIORITY",
                            "explanation": "Prolonged eyelid closure alert",
                        },
                    )
                    alert_id = alert_resp.json()["alert"]["alert_id"]
                    ev1 = _receive_matching(ws1, {"monitoring_event"})
                    al1 = _receive_matching(ws1, {"fatigue_alert_created"})
                    al2 = _receive_matching(ws2, {"fatigue_alert_created"})
                    self.assertEqual(ev1["data"]["event_id"], "evt_ws_alert")
                    self.assertEqual(al1["data"]["alert_id"], alert_id)
                    self.assertEqual(al2["data"]["alert_id"], alert_id)

                # ws2 has now disconnected; ws1 MUST still receive alert_acknowledged
                # and device_disconnected without any failure!
                client.post(
                    f"/api/alerts/{alert_id}/acknowledge",
                    headers={"X-Client-Role": "manager"},
                    json={"actor_id": "dispatcher_ws"},
                )
                ack_msg = _receive_matching(ws1, {"alert_acknowledged"})
                self.assertEqual(ack_msg["data"]["alert_id"], alert_id)

                client.post(
                    f"/api/alerts/{alert_id}/resolve",
                    headers={"X-Client-Role": "manager"},
                    json={"actor_id": "dispatcher_ws"},
                )
                res_msg = _receive_matching(ws1, {"alert_resolved"})
                self.assertEqual(res_msg["data"]["alert_id"], alert_id)

                client.post(
                    "/api/devices/dev_ws/heartbeat",
                    json={"connection_status": "DISCONNECTED"},
                )
                disc_msg = _receive_matching(ws1, {"device_disconnected"})
                self.assertEqual(disc_msg["data"]["device_id"], "dev_ws")

                client.post("/api/sessions/sess_ws/end", json={})
                end_msg = _receive_matching(ws1, {"session_ended"})
                self.assertEqual(end_msg["data"]["session_id"], "sess_ws")

    def test_module7_and_module8_integration_adapters(self) -> None:
        with TestClient(self.app) as client:
            http_client = BackendHTTPClient(client=client)

            # Setup driver & Module 8 simulated embedded device
            http_client.create_driver(
                {
                    "driver_id": "drv_m78",
                    "full_name": "Module 7/8 Integration Driver",
                    "employee_code": "EMP-M78",
                    "shift_status": "DRIVING",
                }
            )
            emb_mgr = EmbeddedDeviceManager()
            emb_mgr.open()
            try:
                status = emb_mgr.get_status()
                reg_res = http_client.register_device(
                    device_health_to_register_payload(
                        status, assigned_driver_id="drv_m78"
                    )
                )
                self.assertEqual(reg_res["device_id"], status.device_id)
            finally:
                emb_mgr.close()

            http_client.start_session(
                {
                    "session_id": "sess_m78",
                    "driver_id": "drv_m78",
                    "device_id": status.device_id,
                }
            )

            # Attach non-blocking telemetry publisher to Module 7 FatigueDecisionEngine
            publisher = BackendTelemetryPublisher(http_client)
            publisher.start()
            engine = FatigueDecisionEngine(session_id="sess_m78")
            publisher.attach_decision_engine(
                engine, driver_id="drv_m78", device_id=status.device_id
            )

            # Feed two consecutive high-probability windows into Module 7
            for idx in range(2):
                pred = RealtimePredictionOutput(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    monotonic_sec=100.0 + idx * 5.0,
                    window_id=f"win_m78_{idx}",
                    window_index=idx,
                    window_duration_sec=60.0,
                    status=PipelineStatus.PREDICTION_READY,
                    model_id="kss_vision_logreg_v1",
                    model_version="5.4.0",
                    prediction={
                        "task": "kss_binary",
                        "class": 1,
                        "label": "fatigued",
                        "positive_probability": 0.91,
                        "decision_margin": 0.41,
                    },
                    modalities={
                        "vision": {
                            "available": True,
                            "quality_ok": True,
                            "status": "GOOD",
                        },
                        "ecg": {
                            "available": True,
                            "quality_ok": True,
                            "status": "GOOD",
                        },
                    },
                    quality={
                        "face_detection_pct": 99.0,
                        "ecg_coverage_pct": 98.0,
                        "valid_rr_count": 55,
                        "ecg_saturated_pct": 0.0,
                        "ecg_flatline": False,
                    },
                    features={"perclos_pct": 38.0},
                    processing={"inference_ms": 2.4},
                )
                engine.process_prediction(pred, now_monotonic_sec=100.0 + idx * 5.0)

            publisher.enqueue_device_status(emb_mgr.get_status())
            self.assertTrue(publisher.flush(timeout_sec=3.0))
            publisher.stop()
            self.assertEqual(publisher.failed_count, 0)

            events_res = client.get("/api/monitoring/events?session_id=sess_m78").json()
            self.assertEqual(events_res["total"], 2)
            alerts_res = client.get("/api/alerts?session_id=sess_m78").json()
            self.assertGreaterEqual(alerts_res["total"], 1)

    def test_simulated_multi_device_fleet(self) -> None:
        with TestClient(self.app) as client:
            summary = run_fleet_simulation(
                FleetSimulationConfig(
                    num_devices=3,
                    cycles=4,
                    interval_sec=0.0,
                    simulate_disconnect_cycle=2,
                    simulate_fatigue_alert=True,
                ),
                http_client=client,
            )

            self.assertEqual(len(summary.driver_ids), 3)
            self.assertEqual(len(summary.device_ids), 3)
            self.assertEqual(len(summary.session_ids), 3)
            self.assertGreaterEqual(summary.events_sent, 11)
            self.assertGreaterEqual(summary.alerts_triggered, 2)
            self.assertEqual(summary.heartbeats_sent, 2)

            drivers = client.get("/api/drivers").json()
            devices = client.get("/api/devices").json()
            sessions = client.get("/api/sessions").json()
            alerts = client.get("/api/alerts").json()
            self.assertEqual(drivers["total"], 3)
            self.assertEqual(devices["total"], 3)
            self.assertEqual(sessions["total"], 3)
            self.assertTrue(
                all(item["status"] == "ENDED" for item in sessions["items"])
            )
            self.assertGreaterEqual(alerts["total"], 2)

            # Verify pagination & filtering on monitoring events and alerts
            paged_ev = client.get(
                "/api/monitoring/events?limit=2&offset=1"
            ).json()
            self.assertEqual(len(paged_ev["items"]), 2)
            self.assertEqual(paged_ev["limit"], 2)
            self.assertEqual(paged_ev["offset"], 1)

            high_alerts = client.get(
                "/api/alerts?level=HIGH_PRIORITY&acknowledgement_status=UNACKNOWLEDGED"
            ).json()
            self.assertGreaterEqual(high_alerts["total"], 1)
            self.assertTrue(
                all(item["level"] == "HIGH_PRIORITY" for item in high_alerts["items"])
            )

    def test_config_yaml_and_memory_db_url_override(self) -> None:
        from src.backend.config import load_backend_config

        with patch.dict(
            os.environ, {"DRIVEALERT_DATABASE_URL": "sqlite:///:memory:"}
        ):
            cfg = load_backend_config("configs/backend.yaml")
            self.assertEqual(cfg.database.url, "sqlite:///:memory:")
            mem_app = create_app(cfg)
            with TestClient(mem_app) as client:
                health = client.get("/api/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["database_status"], "ok")


if __name__ == "__main__":
    unittest.main()
