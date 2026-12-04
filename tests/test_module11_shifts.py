"""Module 11 backend tests for Shift Management, overlaps, breaks, check-in/out & WS events."""

from __future__ import annotations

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
DEVICE_HEADERS = {"X-Client-Role": "device"}


class TestModule11ShiftManagement(unittest.TestCase):
    """End-to-end backend tests for /api/shifts and WebSocket shift lifecycle events."""

    def _create_test_client(self, tmpdir: str) -> TestClient:
        db_path = os.path.join(tmpdir, "m11_shifts.db")
        app = create_app(
            BackendConfig(
                server=ServerConfig(host="127.0.0.1", port=8000),
                database=DatabaseConfig(url=f"sqlite:///{db_path}"),
                websocket=WebSocketConfig(),
                monitoring=MonitoringAPIConfig(),
                dispatch_policy=DispatchPolicyConfig(check_in_grace_minutes=15),
            )
        )
        return TestClient(app)

    def _seed_driver(self, client: TestClient, driver_id: str, code: str, name: str) -> None:
        res = client.post(
            "/api/drivers",
            json={
                "driver_id": driver_id,
                "full_name": name,
                "employee_code": code,
                "shift_status": "OFF_DUTY",
            },
        )
        self.assertEqual(res.status_code, 201)

    def test_shift_crud_breaks_overlap_checkin_checkout_and_analytics(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self._create_test_client(tmpdir) as client:
                self._seed_driver(client, "drv_s1", "EMP-S1", "Asha Patel")
                self._seed_driver(client, "drv_s2", "EMP-S2", "Vikram Rao")

                now = datetime.now(timezone.utc)
                t_start = now - timedelta(minutes=30)
                t_end = now + timedelta(hours=7, minutes=30)
                brk_start = now + timedelta(hours=3)
                brk_end = now + timedelta(hours=3, minutes=30)

                # Device role forbidden on shift creation
                forb = client.post(
                    "/api/shifts",
                    headers=DEVICE_HEADERS,
                    json={
                        "shift_name": "Unauthorized",
                        "start_time": t_start.isoformat(),
                        "end_time": t_end.isoformat(),
                    },
                )
                self.assertEqual(forb.status_code, 403)

                # Invalid break outside shift rejected (422)
                bad_brk = client.post(
                    "/api/shifts",
                    headers=MANAGER_HEADERS,
                    json={
                        "shift_name": "Bad Break",
                        "start_time": t_start.isoformat(),
                        "end_time": t_end.isoformat(),
                        "break_schedule": [
                            {
                                "label": "Out of bounds",
                                "start_time": (t_end + timedelta(minutes=5)).isoformat(),
                                "end_time": (t_end + timedelta(minutes=25)).isoformat(),
                            }
                        ],
                    },
                )
                self.assertEqual(bad_brk.status_code, 422)

                with client.websocket_connect("/ws/fleet") as ws:
                    # Create shift with drv_s1 assigned
                    create_res = client.post(
                        "/api/shifts",
                        headers=MANAGER_HEADERS,
                        json={
                            "shift_id": "shf_day_1",
                            "shift_name": "Northbound Day Shift",
                            "start_time": t_start.isoformat(),
                            "end_time": t_end.isoformat(),
                            "required_drivers": 2,
                            "vehicle_id": "TRK-401",
                            "break_schedule": [
                                {
                                    "label": "Mid-shift Break",
                                    "start_time": brk_start.isoformat(),
                                    "end_time": brk_end.isoformat(),
                                }
                            ],
                            "driver_ids": ["drv_s1"],
                        },
                    )
                    self.assertEqual(create_res.status_code, 201)
                    body = create_res.json()
                    self.assertEqual(body["assigned_count"], 1)
                    self.assertEqual(body["coverage_pct"], 50.0)
                    # Start was 30m ago (> 15m grace) -> drv_s1 flagged missed_check_in
                    self.assertEqual(body["missed_check_in_count"], 1)
                    self.assertTrue(body["assignments"][0]["missed_check_in"])

                    ws_created = ws.receive_json()
                    self.assertEqual(ws_created["event_type"], "shift_created")

                    # Overlapping shift for drv_s1 rejected (409)
                    overlap_res = client.post(
                        "/api/shifts",
                        headers=MANAGER_HEADERS,
                        json={
                            "shift_id": "shf_overlap",
                            "shift_name": "Overlapping Shift",
                            "start_time": (t_start + timedelta(hours=1)).isoformat(),
                            "end_time": (t_end + timedelta(hours=1)).isoformat(),
                            "driver_ids": ["drv_s1"],
                        },
                    )
                    self.assertEqual(overlap_res.status_code, 409)

                    # Assign drv_s2 cleanly -> coverage 100%
                    asgn_res = client.post(
                        "/api/shifts/shf_day_1/assignments",
                        headers=MANAGER_HEADERS,
                        json={"driver_id": "drv_s2", "actor_id": "mgr_01"},
                    )
                    self.assertEqual(asgn_res.status_code, 200)
                    self.assertEqual(asgn_res.json()["coverage_pct"], 100.0)
                    ws_asgn = ws.receive_json()
                    self.assertEqual(ws_asgn["event_type"], "driver_assignment_changed")

                    # Check in drv_s1 -> shift transitions SCHEDULED -> ACTIVE
                    ci_res = client.post(
                        "/api/shifts/shf_day_1/check-in",
                        headers=MANAGER_HEADERS,
                        json={"driver_id": "drv_s1", "timestamp": now.isoformat()},
                    )
                    self.assertEqual(ci_res.status_code, 200)
                    ci_json = ci_res.json()
                    self.assertEqual(ci_json["status"], "ACTIVE")
                    self.assertEqual(ci_json["checked_in_count"], 1)
                    self.assertEqual(ci_json["missed_check_in_count"], 1)  # drv_s2 still not checked in

                    seen_types = {ws.receive_json()["event_type"], ws.receive_json()["event_type"]}
                    self.assertEqual(seen_types, {"shift_started", "driver_checked_in"})

                    # Analytics summary reflects active shift & missed check-in
                    summary = client.get("/api/shifts/analytics/summary").json()
                    self.assertEqual(summary["active_count"], 1)
                    self.assertEqual(summary["checked_in_active_count"], 1)
                    self.assertEqual(summary["missed_check_in_count"], 1)
                    self.assertEqual(summary["utilization_pct"], 50.0)

                    # Unassign drv_s2 then check out drv_s1 -> shift completes automatically
                    un_res = client.delete(
                        "/api/shifts/shf_day_1/assignments/drv_s2",
                        headers=MANAGER_HEADERS,
                    )
                    self.assertEqual(un_res.status_code, 200)
                    ws.receive_json()

                    co_res = client.post(
                        "/api/shifts/shf_day_1/check-out",
                        headers=MANAGER_HEADERS,
                        json={
                            "driver_id": "drv_s1",
                            "timestamp": (now + timedelta(hours=2)).isoformat(),
                        },
                    )
                    self.assertEqual(co_res.status_code, 200)
                    self.assertEqual(co_res.json()["status"], "COMPLETED")
                    out_events = {ws.receive_json()["event_type"], ws.receive_json()["event_type"]}
                    self.assertEqual(out_events, {"driver_checked_out", "shift_completed"})

                # Driver shift history includes completed shift
                hist = client.get("/api/shifts/drivers/drv_s1/history").json()
                self.assertEqual(hist["total"], 1)
                self.assertEqual(hist["items"][0]["shift_id"], "shf_day_1")

    def test_update_shift_rejects_overlap_introduced_by_window_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with self._create_test_client(tmpdir) as client:
                self._seed_driver(client, "drv_u1", "EMP-U1", "Neha Kulkarni")
                base = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)

                r1 = client.post(
                    "/api/shifts",
                    headers=MANAGER_HEADERS,
                    json={
                        "shift_id": "shf_morn",
                        "shift_name": "Morning",
                        "start_time": base.isoformat(),
                        "end_time": (base + timedelta(hours=4)).isoformat(),
                        "driver_ids": ["drv_u1"],
                    },
                )
                r2 = client.post(
                    "/api/shifts",
                    headers=MANAGER_HEADERS,
                    json={
                        "shift_id": "shf_eve",
                        "shift_name": "Evening",
                        "start_time": (base + timedelta(hours=6)).isoformat(),
                        "end_time": (base + timedelta(hours=10)).isoformat(),
                        "driver_ids": ["drv_u1"],
                    },
                )
                self.assertEqual(r1.status_code, 201)
                self.assertEqual(r2.status_code, 201)

                # Moving evening shift earlier into morning shift overlaps -> 409
                upd = client.patch(
                    "/api/shifts/shf_eve",
                    headers=MANAGER_HEADERS,
                    json={
                        "start_time": (base + timedelta(hours=3)).isoformat(),
                        "end_time": (base + timedelta(hours=8)).isoformat(),
                    },
                )
                self.assertEqual(upd.status_code, 409)
