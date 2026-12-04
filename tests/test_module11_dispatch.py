"""Module 11 backend tests for Availability Engine, Dispatch Scoring, Overrides, Concurrency & WS."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from src.backend.config import (
    BackendConfig,
    DatabaseConfig,
    DispatchPolicyConfig,
    MonitoringAPIConfig,
    ServerConfig,
    WebSocketConfig,
)
from src.backend.main import create_app


MANAGER_HEADERS = {"X-Client-Role": "manager"}


class TestModule11DispatchAndAvailability(unittest.TestCase):
    """Tests covering driver availability, rule-based dispatch scoring, overrides, concurrency & WS."""

    def _create_app(self, tmpdir: str, *, rest_min: int = 480) -> TestClient:
        db_path = os.path.join(tmpdir, "m11_dispatch.db")
        app = create_app(
            BackendConfig(
                server=ServerConfig(host="127.0.0.1", port=8000),
                database=DatabaseConfig(url=f"sqlite:///{db_path}"),
                websocket=WebSocketConfig(),
                monitoring=MonitoringAPIConfig(),
                dispatch_policy=DispatchPolicyConfig(
                    min_rest_between_shifts_minutes=rest_min,
                    monitoring_freshness_window_sec=300,
                ),
            )
        )
        return TestClient(app)

    def _create_driver(
        self, client: TestClient, driver_id: str, code: str, name: str, shift_status: str = "ON_DUTY"
    ) -> None:
        res = client.post(
            "/api/drivers",
            json={
                "driver_id": driver_id,
                "full_name": name,
                "employee_code": code,
                "shift_status": shift_status,
            },
        )
        self.assertEqual(res.status_code, 201)

    def test_availability_separation_rest_device_stale_and_unresolved_alert(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self._create_app(tmpdir, rest_min=480) as client:
                now = datetime.now(timezone.utc)
                self._create_driver(client, "drv_ready", "EMP-D1", "Meera Nair", "ON_DUTY")
                self._create_driver(client, "drv_rest", "EMP-D2", "Kabir Sen", "OFF_DUTY")
                self._create_driver(client, "drv_alert", "EMP-D3", "Rohan Iyer", "ON_DUTY")

                # Update qualifications
                prof = client.patch(
                    "/api/availability/drv_ready/profile",
                    headers=MANAGER_HEADERS,
                    json={"qualifications": ["STANDARD", "HEAVY_TRUCK"]},
                )
                self.assertEqual(prof.status_code, 200)
                self.assertIn("HEAVY_TRUCK", prof.json()["qualifications"])

                # drv_ready: disconnected device -> NOT fatigued, affects readiness only
                client.post(
                    "/api/devices/register",
                    json={
                        "device_id": "dev_off_1",
                        "device_type": "ESP32",
                        "assigned_driver_id": "drv_ready",
                        "connection_status": "DISCONNECTED",
                        "is_simulated": False,
                    },
                )
                # Stale monitoring telemetry for drv_ready (15 min old > 300s window)
                client.post(
                    "/api/sessions/start",
                    json={
                        "session_id": "sess_stale",
                        "driver_id": "drv_ready",
                        "device_id": "dev_off_1",
                    },
                )
                client.post(
                    "/api/monitoring/events",
                    json={
                        "event_id": "evt_stale_1",
                        "session_id": "sess_stale",
                        "driver_id": "drv_ready",
                        "device_id": "dev_off_1",
                        "timestamp": (now - timedelta(minutes=15)).isoformat(),
                        "decision_state": "NORMAL",
                        "alert_level": "INFO",
                        "explanation": "Older telemetry",
                    },
                )
                # Device disconnects afterward (must affect readiness only, never label fatigued)
                client.post(
                    "/api/devices/dev_off_1/heartbeat",
                    json={"connection_status": "DISCONNECTED"},
                )

                # drv_rest: finished a shift only 2 hours ago (< 8h policy)
                shf = client.post(
                    "/api/shifts",
                    headers=MANAGER_HEADERS,
                    json={
                        "shift_id": "shf_prev",
                        "shift_name": "Previous Haul",
                        "start_time": (now - timedelta(hours=10)).isoformat(),
                        "end_time": (now - timedelta(hours=2)).isoformat(),
                        "status": "COMPLETED",
                        "driver_ids": ["drv_rest"],
                    },
                )
                self.assertEqual(shf.status_code, 201)

                # drv_alert: unresolved HIGH_PRIORITY alert + fresh monitoring
                client.post(
                    "/api/devices/register",
                    json={
                        "device_id": "dev_live_3",
                        "device_type": "SIMULATED",
                        "assigned_driver_id": "drv_alert",
                        "connection_status": "CONNECTED",
                    },
                )
                client.post(
                    "/api/sessions/start",
                    json={
                        "session_id": "sess_alert",
                        "driver_id": "drv_alert",
                        "device_id": "dev_live_3",
                    },
                )
                client.post(
                    "/api/monitoring/events",
                    json={
                        "event_id": "evt_hp_3",
                        "session_id": "sess_alert",
                        "driver_id": "drv_alert",
                        "device_id": "dev_live_3",
                        "timestamp": (now - timedelta(seconds=30)).isoformat(),
                        "decision_state": "ALERT_ACTIVE",
                        "alert_level": "HIGH_PRIORITY",
                        "explanation": "Sustained drowsiness signature",
                        "active_alert": {
                            "alert_id": "alt_hp_3",
                            "level": "HIGH_PRIORITY",
                            "decision_state": "ALERT_ACTIVE",
                            "reason": "Persistent PERCLOS + HRV elevation",
                        },
                    },
                )

                av_ready = client.get("/api/availability/drv_ready").json()
                self.assertEqual(av_ready["device_status"], "DISCONNECTED")
                self.assertEqual(av_ready["monitoring_status"], "STALE_TELEMETRY")
                self.assertEqual(av_ready["safety_review_status"], "CLEAR")
                self.assertTrue(av_ready["available_for_dispatch"])

                av_rest = client.get("/api/availability/drv_rest").json()
                self.assertFalse(av_rest["rest_compliant"])
                self.assertFalse(av_rest["available_for_dispatch"])

                av_alert = client.get("/api/availability/drv_alert").json()
                self.assertEqual(av_alert["monitoring_status"], "LIVE_FRESH")
                self.assertEqual(av_alert["safety_review_status"], "HIGH_PRIORITY_REVIEW_PENDING")
                self.assertTrue(av_alert["requires_safety_review"])
                # Model alert must NOT independently declare driver unfit/unavailable
                self.assertTrue(av_alert["available_for_dispatch"])

    def test_dispatch_recommendations_safety_ack_override_history_and_ws(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self._create_app(tmpdir, rest_min=480) as client:
                now = datetime.now(timezone.utc)
                self._create_driver(client, "drv_best", "EMP-10", "Priya Sharma", "ON_DUTY")
                self._create_driver(client, "drv_flagged", "EMP-11", "Arjun Mehta", "ON_DUTY")
                self._create_driver(client, "drv_rest_short", "EMP-12", "Sonal Verma", "OFF_DUTY")

                # drv_rest_short ended shift 90 min ago -> excluded on policy rest deficit
                client.post(
                    "/api/shifts",
                    headers=MANAGER_HEADERS,
                    json={
                        "shift_id": "shf_short",
                        "shift_name": "Earlier Night",
                        "start_time": (now - timedelta(hours=9)).isoformat(),
                        "end_time": (now - timedelta(minutes=90)).isoformat(),
                        "status": "COMPLETED",
                        "driver_ids": ["drv_rest_short"],
                    },
                )

                # drv_best has connected device & fresh monitoring
                client.post(
                    "/api/devices/register",
                    json={
                        "device_id": "dev_best",
                        "assigned_driver_id": "drv_best",
                        "connection_status": "CONNECTED",
                    },
                )
                client.post(
                    "/api/sessions/start",
                    json={"session_id": "sess_best", "driver_id": "drv_best", "device_id": "dev_best"},
                )
                client.post(
                    "/api/monitoring/events",
                    json={
                        "event_id": "evt_best",
                        "session_id": "sess_best",
                        "driver_id": "drv_best",
                        "device_id": "dev_best",
                        "timestamp": now.isoformat(),
                        "decision_state": "NORMAL",
                        "alert_level": "INFO",
                        "explanation": "Normal monitoring baseline",
                    },
                )

                # drv_flagged has unresolved HIGH_PRIORITY alert
                client.post(
                    "/api/devices/register",
                    json={
                        "device_id": "dev_flg",
                        "assigned_driver_id": "drv_flagged",
                        "connection_status": "CONNECTED",
                    },
                )
                client.post(
                    "/api/sessions/start",
                    json={"session_id": "sess_flg", "driver_id": "drv_flagged", "device_id": "dev_flg"},
                )
                client.post(
                    "/api/monitoring/events",
                    json={
                        "event_id": "evt_flg",
                        "session_id": "sess_flg",
                        "driver_id": "drv_flagged",
                        "device_id": "dev_flg",
                        "timestamp": now.isoformat(),
                        "decision_state": "ALERT_ACTIVE",
                        "alert_level": "HIGH_PRIORITY",
                        "explanation": "Fatigue episode triggered",
                        "active_alert": {
                            "alert_id": "alt_flg",
                            "level": "HIGH_PRIORITY",
                            "decision_state": "ALERT_ACTIVE",
                            "reason": "Unacknowledged drowsiness alert",
                        },
                    },
                )

                with client.websocket_connect("/ws/fleet") as ws:
                    req_res = client.post(
                        "/api/dispatch/requests",
                        headers=MANAGER_HEADERS,
                        json={
                            "request_id": "dsp_corr_1",
                            "title": "Highway Corridor Express",
                            "route_description": "Hub A -> Depot C",
                            "vehicle_id": "TRK-900",
                            "scheduled_start": (now + timedelta(minutes=20)).isoformat(),
                            "scheduled_end": (now + timedelta(hours=4)).isoformat(),
                            "priority": "HIGH",
                            "idempotency_key": "req-key-1",
                        },
                    )
                    self.assertEqual(req_res.status_code, 201)
                    # Idempotent duplicate returns same request_id
                    dup_req = client.post(
                        "/api/dispatch/requests",
                        headers=MANAGER_HEADERS,
                        json={
                            "title": "Highway Corridor Express",
                            "scheduled_start": (now + timedelta(minutes=20)).isoformat(),
                            "scheduled_end": (now + timedelta(hours=4)).isoformat(),
                            "idempotency_key": "req-key-1",
                        },
                    )
                    self.assertEqual(dup_req.json()["request_id"], "dsp_corr_1")
                    self.assertEqual(ws.receive_json()["event_type"], "dispatch_request_created")

                    rec_res = client.get("/api/dispatch/requests/dsp_corr_1/recommendations")
                    self.assertEqual(rec_res.status_code, 200)
                    rec = rec_res.json()
                    self.assertEqual(rec["eligible_count"], 2)
                    self.assertEqual(rec["excluded_count"], 1)
                    self.assertEqual(rec["candidates"][0]["driver_id"], "drv_best")
                    self.assertTrue(rec["candidates"][0]["recommended"])
                    self.assertEqual(len(rec["candidates"][0]["factor_scores"]), 6)
                    self.assertEqual(ws.receive_json()["event_type"], "dispatch_recommendation_generated")

                    # Confirming drv_flagged without safety_review_acknowledged -> 422
                    no_ack = client.post(
                        "/api/dispatch/requests/dsp_corr_1/confirm",
                        headers=MANAGER_HEADERS,
                        json={
                            "driver_id": "drv_flagged",
                            "actor_id": "mgr_01",
                            "override": True,
                            "override_reason": "Trying without ack",
                            "safety_review_acknowledged": False,
                        },
                    )
                    self.assertEqual(no_ack.status_code, 422)

                    # Overriding without override_reason -> 422
                    no_reason = client.post(
                        "/api/dispatch/requests/dsp_corr_1/confirm",
                        headers=MANAGER_HEADERS,
                        json={
                            "driver_id": "drv_flagged",
                            "actor_id": "mgr_01",
                            "override": True,
                            "safety_review_acknowledged": True,
                        },
                    )
                    self.assertEqual(no_reason.status_code, 422)

                    # Valid manager override with reason + safety ack succeeds & broadcasts
                    ovr = client.post(
                        "/api/dispatch/requests/dsp_corr_1/confirm",
                        headers=MANAGER_HEADERS,
                        json={
                            "driver_id": "drv_flagged",
                            "actor_id": "mgr_01",
                            "override": True,
                            "override_reason": "Driver rested during depot stop & safety call cleared",
                            "safety_review_acknowledged": True,
                        },
                    )
                    self.assertEqual(ovr.status_code, 200)
                    ovr_json = ovr.json()
                    self.assertEqual(ovr_json["decision_type"], "OVERRIDDEN")
                    self.assertFalse(ovr_json["was_top_recommendation"])
                    self.assertEqual(ws.receive_json()["event_type"], "dispatch_assignment_overridden")

                hist = client.get("/api/dispatch/history").json()
                self.assertEqual(hist["total"], 1)
                self.assertEqual(hist["items"][0]["driver_id"], "drv_flagged")

                analytics = client.get("/api/dispatch/analytics/summary").json()
                self.assertEqual(analytics["assigned_requests_count"], 1)
                self.assertEqual(analytics["override_count"], 1)
                self.assertEqual(analytics["override_rate_pct"], 100.0)

    def test_concurrent_assignment_double_booking_prevented(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self._create_app(tmpdir) as client:
                now = datetime.now(timezone.utc)
                self._create_driver(client, "drv_c1", "EMP-C1", "Concurrent Driver 1", "ON_DUTY")
                self._create_driver(client, "drv_c2", "EMP-C2", "Concurrent Driver 2", "ON_DUTY")

                # Two overlapping dispatch requests created
                for rid in ("dsp_race_1", "dsp_race_2"):
                    r = client.post(
                        "/api/dispatch/requests",
                        headers=MANAGER_HEADERS,
                        json={
                            "request_id": rid,
                            "title": f"Race Route {rid}",
                            "scheduled_start": (now + timedelta(hours=1)).isoformat(),
                            "scheduled_end": (now + timedelta(hours=5)).isoformat(),
                        },
                    )
                    self.assertEqual(r.status_code, 201)

                # Race two confirmations on the SAME dispatch request -> exactly 1 succeeds (200), 1 conflicts (409)
                def confirm_req1(driver_id: str) -> int:
                    res = client.post(
                        "/api/dispatch/requests/dsp_race_1/confirm",
                        headers=MANAGER_HEADERS,
                        json={
                            "driver_id": driver_id,
                            "actor_id": f"mgr_{driver_id}",
                            "override": True,
                            "override_reason": "Concurrent test confirm",
                        },
                    )
                    return res.status_code

                with ThreadPoolExecutor(max_workers=2) as pool:
                    codes = sorted(pool.map(confirm_req1, ["drv_c1", "drv_c2"]))
                self.assertEqual(codes, [200, 409])

                # Find whichever driver won dsp_race_1, try confirming same driver onto overlapping dsp_race_2 -> 409
                assigned_driver = client.get("/api/dispatch/requests/dsp_race_1").json()["assigned_driver_id"]
                overlap_confirm = client.post(
                    "/api/dispatch/requests/dsp_race_2/confirm",
                    headers=MANAGER_HEADERS,
                    json={
                        "driver_id": assigned_driver,
                        "actor_id": "mgr_02",
                        "override": True,
                        "override_reason": "Should fail overlap check",
                    },
                )
                self.assertEqual(overlap_confirm.status_code, 409)
