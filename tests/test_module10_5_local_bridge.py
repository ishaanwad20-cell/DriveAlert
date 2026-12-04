"""Tests for DriveAlert Module 10.5 Local Camera-to-Module-6 Bridge."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

import cv2
from fastapi.testclient import TestClient
import numpy as np
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import InvalidStatus

from src.backend.config import (
    BackendConfig,
    DatabaseConfig,
    MonitoringAPIConfig,
    ServerConfig,
    WebSocketConfig,
)
from src.backend.main import create_app
from src.local_bridge.config import (
    BridgeServerConfig,
    LocalBridgeConfig,
    load_local_bridge_config,
)
from src.local_bridge.frame_queue import BoundedCameraFrameQueue
from src.local_bridge.protocol import (
    FrameValidationError,
    decode_camera_frame_packet,
    encode_camera_frame_packet,
)
from src.local_bridge.runner import LocalBridgeSessionRunner
from src.local_bridge.security import EphemeralPairingManager


def _make_jpeg_bytes(width: int = 320, height: int = 240, quality: int = 85) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (width - 40, height - 40), (180, 210, 240), -1)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("Failed to encode synthetic test JPEG")
    return buf.tobytes()


class TestModule105LocalBridge(unittest.TestCase):
    """Comprehensive verification for Module 10.5 loopback bridge and Module 6 injection."""

    def test_loopback_validation_rejects_wildcard_and_remote_hosts(self) -> None:
        cfg = load_local_bridge_config("configs/local_bridge.yaml")
        self.assertEqual(cfg.server.host, "127.0.0.1")

        bad_cfg = LocalBridgeConfig(
            server=BridgeServerConfig(host="0.0.0.0", port=8765)
        )
        with self.assertRaises(ValueError):
            bad_cfg.validate()

        remote_cfg = LocalBridgeConfig(
            server=BridgeServerConfig(host="192.168.1.50", port=8765)
        )
        with self.assertRaises(ValueError):
            remote_cfg.validate()

    def test_frame_packet_encoding_decoding_and_validation(self) -> None:
        jpeg = _make_jpeg_bytes(320, 240)
        pkt = encode_camera_frame_packet(seq=7, client_ts_ms=1234.5, jpeg_bytes=jpeg)
        decoded = decode_camera_frame_packet(
            pkt, max_payload_bytes=1_048_576, max_width=1280, max_height=720
        )
        self.assertEqual(decoded.seq, 7)
        self.assertEqual(decoded.width, 320)
        self.assertEqual(decoded.height, 240)

        # Oversized payload rejected
        with self.assertRaises(FrameValidationError):
            decode_camera_frame_packet(
                pkt, max_payload_bytes=64, max_width=1280, max_height=720
            )

        # Oversized dimensions rejected
        big_jpeg = _make_jpeg_bytes(1300, 740)
        big_pkt = encode_camera_frame_packet(1, 10.0, big_jpeg)
        with self.assertRaises(FrameValidationError):
            decode_camera_frame_packet(
                big_pkt, max_payload_bytes=1_048_576, max_width=1280, max_height=720
            )

        # Corrupt / non-JPEG bytes rejected
        corrupt_pkt = encode_camera_frame_packet(2, 20.0, b"NOT_A_JPEG_STREAM")
        with self.assertRaises(FrameValidationError):
            decode_camera_frame_packet(
                corrupt_pkt, max_payload_bytes=1_048_576, max_width=1280, max_height=720
            )

    def test_pairing_manager_and_bounded_queue_semantics(self) -> None:
        pairing = EphemeralPairingManager(token_ttl_sec=60.0)
        tok1 = pairing.current_token()
        self.assertTrue(pairing.verify_token(tok1))
        self.assertFalse(pairing.verify_token("invalid-token"))

        tok2 = pairing.rotate_token()
        self.assertNotEqual(tok1, tok2)
        self.assertFalse(pairing.verify_token(tok1))
        self.assertTrue(pairing.verify_token(tok2))

        q = BoundedCameraFrameQueue(maxsize=3, stale_frame_age_sec=5.0)
        jpeg = _make_jpeg_bytes(160, 120)

        def make_dec(seq: int, ts: float):
            return decode_camera_frame_packet(
                encode_camera_frame_packet(seq, ts, jpeg),
                max_payload_bytes=1_048_576,
                max_width=1280,
                max_height=720,
            )

        # Accept monotonic frames 1..5 -> bounded maxsize=3 drops oldest (1 & 2)
        for idx in range(1, 6):
            self.assertTrue(q.push(make_dec(idx, float(idx * 100))))

        # Duplicate seq=5 rejected
        self.assertFalse(q.push(make_dec(5, 600.0)))
        # Out-of-order seq=4 rejected
        self.assertFalse(q.push(make_dec(4, 700.0)))
        # Out-of-order timestamp rejected
        self.assertFalse(q.push(make_dec(6, 400.0)))

        metrics = q.snapshot_metrics()
        self.assertEqual(int(metrics["accepted_frames"]), 5)
        self.assertEqual(int(metrics["dropped_frames"]), 2)
        self.assertEqual(int(metrics["duplicate_rejected"]), 1)
        self.assertEqual(int(metrics["out_of_order_rejected"]), 2)

        first_popped = q.pop(timeout_sec=0.5)
        self.assertIsNotNone(first_popped)
        self.assertEqual(first_popped.seq, 3)

    def test_live_loopback_bridge_security_module6_processing_and_module9_privacy(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "m10_5_test.db")
            backend_cfg = BackendConfig(
                server=ServerConfig(host="127.0.0.1", port=8000),
                database=DatabaseConfig(url=f"sqlite:///{db_path}"),
                websocket=WebSocketConfig(),
                monitoring=MonitoringAPIConfig(),
            )
            backend_app = create_app(backend_cfg)

            bridge_cfg = load_local_bridge_config("configs/local_bridge.yaml")
            bridge_cfg.server.port = 0  # Ephemeral free loopback port
            bridge_cfg.stream.frame_read_timeout_sec = 0.5

            with TestClient(backend_app) as api_client:
                api_client.post(
                    "/api/drivers",
                    json={
                        "driver_id": "drv_bridge",
                        "full_name": "Bridge Test Driver",
                        "employee_code": "EMP-BRG-01",
                    },
                )
                api_client.post(
                    "/api/devices/register",
                    json={
                        "device_id": "dev_bridge",
                        "device_type": "DESKTOP_PROTOTYPE",
                        "assigned_driver_id": "drv_bridge",
                        "is_simulated": False,
                    },
                )
                api_client.post(
                    "/api/sessions/start",
                    json={
                        "session_id": "sess_bridge",
                        "driver_id": "drv_bridge",
                        "device_id": "dev_bridge",
                    },
                )

                runner = LocalBridgeSessionRunner(
                    bridge_cfg,
                    driver_id="drv_bridge",
                    device_id="dev_bridge",
                    session_id="sess_bridge",
                    backend_http_client=api_client,
                    enable_backend_publishing=True,
                )
                token = runner.start()

                try:
                    ws_url = f"ws://127.0.0.1:{runner.server.bound_port}{bridge_cfg.server.path}"

                    # Load 3 real frames from DROZY sample if present, else synthetic frames
                    drozy_sample = Path("data/external/drozy/raw/videos_i8/1-1.mp4")
                    jpegs = []
                    if drozy_sample.exists():
                        cap = cv2.VideoCapture(str(drozy_sample))
                        for _ in range(4):
                            ok, frame = cap.read()
                            if ok and frame is not None:
                                _, enc = cv2.imencode(".jpg", frame)
                                jpegs.append(enc.tobytes())
                        cap.release()
                    while len(jpegs) < 4:
                        jpegs.append(_make_jpeg_bytes(320, 240))

                    async def exercise_bridge() -> dict:
                        # 1. Disallowed origin must be rejected on handshake
                        with self.assertRaises(InvalidStatus):
                            async with ws_connect(
                                ws_url, origin="http://evil.example.com"
                            ):
                                pass

                        # 2. Invalid pairing token must be rejected
                        async with ws_connect(
                            ws_url, origin="http://127.0.0.1:5173"
                        ) as bad_ws:
                            await bad_ws.send(
                                json.dumps({"type": "pair", "token": "wrong-token"})
                            )
                            err_resp = json.loads(await bad_ws.recv())
                            self.assertEqual(err_resp["code"], "PAIRING_FAILED")

                        # 3. Valid origin + valid pairing streams frames into Module 6 CameraWorker
                        async with ws_connect(
                            ws_url, origin="http://127.0.0.1:5173"
                        ) as ws:
                            await ws.send(
                                json.dumps({"type": "pair", "token": token})
                            )
                            paired = json.loads(await ws.recv())
                            self.assertEqual(paired["type"], "paired")

                            # Concurrent 2nd paired client is blocked
                            async with ws_connect(
                                ws_url, origin="http://127.0.0.1:5173"
                            ) as ws2:
                                await ws2.send(
                                    json.dumps({"type": "pair", "token": token})
                                )
                                busy_msg = json.loads(await ws2.recv())
                                self.assertEqual(busy_msg["code"], "STREAM_BUSY")

                            for idx, jpg in enumerate(jpegs, start=1):
                                await ws.send(
                                    encode_camera_frame_packet(
                                        idx, float(idx * 100), jpg
                                    )
                                )
                                await asyncio.sleep(0.08)

                            # Receive derived status message from local bridge
                            status_msg = json.loads(await ws.recv())
                            if status_msg.get("type") == "warning":
                                status_msg = json.loads(await ws.recv())

                            await ws.send(json.dumps({"type": "stop"}))

                        # 4. Reconnect cleanly after browser disconnect
                        async with ws_connect(
                            ws_url, origin="http://127.0.0.1:5173"
                        ) as ws_reconn:
                            await ws_reconn.send(
                                json.dumps({"type": "pair", "token": token})
                            )
                            re_paired = json.loads(await ws_reconn.recv())
                            self.assertEqual(re_paired["type"], "paired")
                            await ws_reconn.send(
                                encode_camera_frame_packet(1, 50.0, jpegs[0])
                            )
                            await asyncio.sleep(0.2)
                            await ws_reconn.send(json.dumps({"type": "stop"}))

                        return status_msg

                    asyncio.run(exercise_bridge())

                    # Allow Module 6 CameraWorker thread brief window to process all queued frames
                    deadline = time.monotonic() + 4.0
                    while time.monotonic() < deadline:
                        if runner.camera_worker.get_status().sample_or_frame_count >= 4:
                            break
                        time.sleep(0.05)

                    cam_stat = runner.camera_worker.get_status()
                    self.assertGreaterEqual(cam_stat.sample_or_frame_count, 4)

                    derived = runner.build_derived_status()
                    self.assertEqual(derived["ecg_connected"], False)
                    self.assertEqual(derived["multimodal_active"], False)
                    self.assertNotIn("frame_bgr", derived)

                    # Emit derived Module 7 DecisionEvent via publisher and verify Module 9 stores NO raw video
                    runner.pipeline.build_status_snapshot()
                    snap_pred = runner.pipeline.build_status_snapshot()
                    dec_ev = runner.decision_engine.process_prediction(snap_pred)
                    runner._publisher.enqueue_decision_event(
                        dec_ev, driver_id="drv_bridge", device_id="dev_bridge"
                    )
                    self.assertTrue(runner._publisher.flush(timeout_sec=3.0))

                    stored_events = api_client.get(
                        "/api/monitoring/events?session_id=sess_bridge"
                    ).json()
                    self.assertGreaterEqual(stored_events["total"], 1)
                    sig_qual = stored_events["items"][0]["signal_quality"]
                    self.assertNotIn("raw_frame", sig_qual)
                    self.assertNotIn("frame_bytes", sig_qual)

                    # Confirm zero video/image files persisted inside tmpdir
                    persisted_media = [
                        p
                        for p in Path(tmpdir).rglob("*")
                        if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".mp4", ".avi"}
                    ]
                    self.assertEqual(persisted_media, [])
                finally:
                    runner.stop()


if __name__ == "__main__":
    unittest.main()
