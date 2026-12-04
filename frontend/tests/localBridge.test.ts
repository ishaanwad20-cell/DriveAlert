import assert from "node:assert/strict";
import test from "node:test";

import { isLoopbackWebSocketUrl } from "../src/config/env.ts";
import {
  LocalBridgeClient,
  encodeBinaryCameraPacket,
  type BridgeWebSocketLike,
  type LocalBridgeConnectionState
} from "../src/services/localBridgeClient.ts";
import {
  deriveAiMonitoringStatus,
  deriveFaceDetectionStatus,
  deriveOverallMonitoringMode
} from "../src/utils/driverConsoleStatus.ts";

class MockBridgeSocket implements BridgeWebSocketLike {
  readyState = 0;
  bufferedAmount = 0;
  sent: Array<string | Uint8Array | ArrayBuffer> = [];
  closed = false;
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  onclose: ((event: { code?: number; reason?: string }) => void) | null = null;

  send(data: string | Uint8Array | ArrayBuffer): void {
    this.sent.push(data);
  }

  close(): void {
    this.closed = true;
    this.readyState = 3;
  }

  triggerOpen(): void {
    this.readyState = 1;
    this.onopen?.({});
  }

  triggerJson(obj: unknown): void {
    this.onmessage?.({ data: JSON.stringify(obj) });
  }
}

test("isLoopbackWebSocketUrl accepts localhost/127.0.0.1 and rejects remote or wildcard hosts", () => {
  assert.equal(isLoopbackWebSocketUrl("ws://127.0.0.1:8765/ws/camera"), true);
  assert.equal(isLoopbackWebSocketUrl("ws://localhost:8765/ws/camera"), true);
  assert.equal(isLoopbackWebSocketUrl("ws://0.0.0.0:8765/ws/camera"), false);
  assert.equal(isLoopbackWebSocketUrl("wss://fleet.example.com/ws/camera"), false);

  assert.throws(() => {
    new LocalBridgeClient({ url: "wss://remote.example.com/ws/camera" });
  });
});

test("encodeBinaryCameraPacket writes DAFM header, seq, timestamp, and JPEG payload", () => {
  const fakeJpeg = new Uint8Array([0xff, 0xd8, 0x01, 0x02, 0xff, 0xd9]);
  const pkt = encodeBinaryCameraPacket(42, 1234.5, fakeJpeg);

  assert.equal(pkt.byteLength, 16 + fakeJpeg.byteLength);
  assert.equal(String.fromCharCode(pkt[0], pkt[1], pkt[2], pkt[3]), "DAFM");
  const view = new DataView(pkt.buffer);
  assert.equal(view.getUint32(4, false), 42);
  assert.equal(view.getFloat64(8, false), 1234.5);
});

test("LocalBridgeClient pairs via control message, forwards binary frames after pairing, and stops cleanly", () => {
  let socket: MockBridgeSocket | null = null;
  let requestedUrl = "";
  const states: LocalBridgeConnectionState[] = [];

  const client = new LocalBridgeClient({
    url: "ws://127.0.0.1:8765/ws/camera",
    socketFactory: (url) => {
      requestedUrl = url;
      socket = new MockBridgeSocket();
      return socket;
    }
  });
  client.subscribeState((s) => states.push(s));

  client.connect("ephemeral-secret-token");
  // Secret MUST NEVER appear in WebSocket URL query string
  assert.equal(requestedUrl, "ws://127.0.0.1:8765/ws/camera");
  assert.equal(client.getState(), "CONNECTING");

  socket!.triggerOpen();
  assert.equal(socket!.sent.length, 1);
  assert.deepEqual(JSON.parse(socket!.sent[0] as string), {
    type: "pair",
    token: "ephemeral-secret-token"
  });

  // Frames blocked before server confirms pairing
  const jpeg = new Uint8Array([0xff, 0xd8, 0xaa, 0xff, 0xd9]);
  assert.equal(client.sendJpegFrame(jpeg), false);

  socket!.triggerJson({
    type: "paired",
    bridge_session_id: "lbr_123",
    max_width: 1280,
    max_height: 720,
    target_fps: 10,
    max_payload_bytes: 1_048_576
  });
  assert.equal(client.getState(), "CONNECTED");
  assert.equal(client.isPaired(), true);

  // Oversized JPEG rejected locally
  assert.equal(client.sendJpegFrame(jpeg, 2), false);
  // Valid JPEG encoded & sent cleanly
  assert.equal(client.sendJpegFrame(jpeg, 1_048_576), true);
  assert.equal(socket!.sent.length, 2);

  // Clean disconnect sends stop control message without stopping camera preview
  client.disconnect();
  assert.equal(client.getState(), "NOT CONNECTED");
  assert.equal(socket!.closed, true);
});

test("driver console keeps PREVIEW ONLY distinct from AI PROCESSING and MULTIMODAL PROCESSING", () => {
  const aiOffline = deriveAiMonitoringStatus({
    backendOnline: false,
    hasSelectedDriver: false,
    activeSession: null,
    device: null,
    latestEvent: null,
    bridgeState: "NOT CONNECTED",
    bridgeStatus: null
  });
  assert.equal(
    deriveOverallMonitoringMode({
      cameraStatus: "CONNECTED",
      bridgeState: "NOT CONNECTED",
      bridgeStatus: null,
      aiMonitoring: aiOffline,
      ecgSensor: { status: "SENSOR UNAVAILABLE", validRrCount: null, detail: "" }
    }),
    "PREVIEW ONLY"
  );

  const bridgeConnectedNoFrames = deriveAiMonitoringStatus({
    backendOnline: true,
    hasSelectedDriver: true,
    activeSession: null,
    device: null,
    latestEvent: null,
    bridgeState: "CONNECTED",
    bridgeStatus: {
      bridge_connected: true,
      vision_pipeline_status: "WARMING_UP",
      camera_worker_connected: false,
      camera_frames_processed: 0
    }
  });
  assert.equal(
    deriveOverallMonitoringMode({
      cameraStatus: "CONNECTED",
      bridgeState: "CONNECTED",
      bridgeStatus: {
        bridge_connected: true,
        vision_pipeline_status: "WARMING_UP",
        camera_worker_connected: false,
        camera_frames_processed: 0
      },
      aiMonitoring: bridgeConnectedNoFrames,
      ecgSensor: { status: "SENSOR UNAVAILABLE", validRrCount: null, detail: "" }
    }),
    "CAMERA STREAMING"
  );

  const bridgeVisionProcessing = deriveAiMonitoringStatus({
    backendOnline: true,
    hasSelectedDriver: true,
    activeSession: null,
    device: null,
    latestEvent: null,
    bridgeState: "CONNECTED",
    bridgeStatus: {
      bridge_connected: true,
      vision_pipeline_status: "WARMING_UP",
      camera_worker_connected: true,
      camera_frames_processed: 12,
      face_detected: true,
      face_present_pct: 92.0,
      ecg_connected: false
    }
  });
  assert.equal(
    deriveOverallMonitoringMode({
      cameraStatus: "CONNECTED",
      bridgeState: "CONNECTED",
      bridgeStatus: {
        bridge_connected: true,
        vision_pipeline_status: "WARMING_UP",
        camera_worker_connected: true,
        camera_frames_processed: 12,
        ecg_connected: false
      },
      aiMonitoring: bridgeVisionProcessing,
      ecgSensor: { status: "SENSOR UNAVAILABLE", validRrCount: null, detail: "" }
    }),
    "AI PROCESSING"
  );

  const bridgeCameraLost = deriveAiMonitoringStatus({
    backendOnline: true,
    hasSelectedDriver: true,
    activeSession: null,
    device: null,
    latestEvent: null,
    bridgeState: "CONNECTED",
    bridgeStatus: {
      bridge_connected: true,
      vision_pipeline_status: "WARMING_UP",
      camera_worker_connected: false,
      camera_health: "UNAVAILABLE",
      camera_frames_processed: 5
    }
  });
  assert.equal(bridgeCameraLost.status, "SENSOR_UNAVAILABLE");
  assert.equal(bridgeCameraLost.isActivePipeline, false);

  const face = deriveFaceDetectionStatus({
    backendOnline: false,
    activeSession: null,
    latestEvent: null,
    bridgeState: "CONNECTED",
    bridgeStatus: {
      bridge_connected: true,
      camera_worker_connected: true,
      face_detected: true,
      face_present_pct: 92.0
    }
  });
  assert.equal(face.status, "FACE DETECTED");
  assert.equal(face.groundedInModule6, true);
});
