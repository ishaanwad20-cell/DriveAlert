import assert from "node:assert/strict";
import test from "node:test";

import type {
  AlertResponse,
  DeviceResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../src/types/api.ts";
import {
  createLocalCameraController,
  type CameraSnapshotState,
  type MediaDevicesLike,
  type MinimalMediaTrack
} from "../src/utils/cameraController.ts";
import {
  buildDriverAlertGuidance,
  deriveAiMonitoringStatus,
  deriveEcgSensorStatus,
  deriveFaceDetectionStatus
} from "../src/utils/driverConsoleStatus.ts";

function createMockTrack(): MinimalMediaTrack & {
  stopCount: number;
  triggerEnded: () => void;
} {
  const listeners = new Set<() => void>();
  return {
    stopCount: 0,
    stop() {
      this.stopCount += 1;
    },
    addEventListener(type: string, cb: () => void) {
      if (type === "ended") listeners.add(cb);
    },
    removeEventListener(type: string, cb: () => void) {
      if (type === "ended") listeners.delete(cb);
    },
    triggerEnded() {
      for (const cb of listeners) cb();
    }
  };
}

test("camera controller requests permission only on explicit startCamera and stops tracks cleanly", async () => {
  let getUserMediaCalls = 0;
  let capturedConstraints: unknown = null;
  const track = createMockTrack();

  const mockMediaDevices: MediaDevicesLike = {
    async getUserMedia(constraints) {
      getUserMediaCalls += 1;
      capturedConstraints = constraints;
      return { getTracks: () => [track] };
    }
  };

  let latestState: CameraSnapshotState | null = null;
  const controller = createLocalCameraController({
    mediaDevices: mockMediaDevices,
    onChange: (snap) => {
      latestState = snap;
    }
  });

  // Never requests camera permission automatically on creation
  assert.equal(getUserMediaCalls, 0);
  assert.equal(controller.getState().status, "STOPPED");

  // Explicit start opens front-facing muted stream
  await controller.startCamera();
  assert.equal(getUserMediaCalls, 1);
  assert.deepEqual(capturedConstraints, {
    video: { facingMode: "user" },
    audio: false
  });
  assert.equal(latestState?.status, "CONNECTED");
  assert.ok(latestState?.stream !== null);

  // Repeated startCamera while already connected does not open duplicate streams
  await controller.startCamera();
  assert.equal(getUserMediaCalls, 1);

  // Stop releases all MediaStream tracks and enters STOPPED state
  controller.stopCamera();
  assert.equal(track.stopCount, 1);
  assert.equal(controller.getState().status, "STOPPED");
  assert.equal(controller.getState().stream, null);

  // Re-start and dispose (component unmount) releases tracks cleanly
  const track2 = createMockTrack();
  mockMediaDevices.getUserMedia = async () => ({ getTracks: () => [track2] });
  await controller.startCamera();
  controller.dispose();
  assert.equal(track2.stopCount, 1);
  assert.equal(controller.getState().stream, null);
});

test("camera controller handles permission denial, missing camera, and mid-session disconnect", async () => {
  const deniedErr = new Error("User denied permission");
  deniedErr.name = "NotAllowedError";

  const controllerDenied = createLocalCameraController({
    mediaDevices: {
      async getUserMedia() {
        throw deniedErr;
      }
    },
    onChange: () => {}
  });
  const deniedSnap = await controllerDenied.startCamera();
  assert.equal(deniedSnap.status, "PERMISSION_DENIED");
  assert.equal(deniedSnap.stream, null);

  const missingErr = new Error("Requested device not found");
  missingErr.name = "NotFoundError";

  const controllerMissing = createLocalCameraController({
    mediaDevices: {
      async getUserMedia() {
        throw missingErr;
      }
    },
    onChange: () => {}
  });
  const missingSnap = await controllerMissing.startCamera();
  assert.equal(missingSnap.status, "UNAVAILABLE");
  assert.equal(missingSnap.stream, null);

  const liveTrack = createMockTrack();
  let lastSnap: CameraSnapshotState | null = null;
  const controllerDisc = createLocalCameraController({
    mediaDevices: {
      async getUserMedia() {
        return { getTracks: () => [liveTrack] };
      }
    },
    onChange: (snap) => {
      lastSnap = snap;
    }
  });
  await controllerDisc.startCamera();
  liveTrack.triggerEnded();
  assert.equal(lastSnap?.status, "DISCONNECTED");
  assert.equal(liveTrack.stopCount, 1);
});

test("driver console telemetry statuses remain honest when backend offline or telemetry missing", () => {
  const offlineAi = deriveAiMonitoringStatus({
    backendOnline: false,
    hasSelectedDriver: true,
    activeSession: null,
    device: null,
    latestEvent: null
  });
  assert.equal(offlineAi.status, "MONITORING STATUS UNAVAILABLE");
  assert.equal(offlineAi.isActivePipeline, false);

  const offlineFace = deriveFaceDetectionStatus({
    backendOnline: false,
    activeSession: null,
    latestEvent: null
  });
  assert.equal(offlineFace.status, "UNAVAILABLE");
  assert.equal(offlineFace.groundedInModule6, false);

  const offlineEcg = deriveEcgSensorStatus({
    backendOnline: false,
    device: null,
    latestEvent: null
  });
  assert.equal(offlineEcg.status, "SENSOR UNAVAILABLE");

  const offlineGuidance = buildDriverAlertGuidance({
    backendOnline: false,
    latestAlert: null,
    latestEvent: null
  });
  assert.equal(offlineGuidance.severity, "UNAVAILABLE");
});

test("driver console maps real Module 6/7/9 telemetry and ECG lead-off cleanly", () => {
  const session: SessionResponse = {
    session_id: "sess_real",
    driver_id: "drv_1",
    device_id: "dev_1",
    status: "ACTIVE",
    started_at: "2026-12-04T11:00:00Z",
    ended_at: null,
    summary_notes: null,
    metadata_json: {}
  };
  const device: DeviceResponse = {
    device_id: "dev_1",
    device_type: "SIMULATED",
    firmware_version: "0.9.0",
    transport: "sim://tcp",
    assigned_driver_id: "drv_1",
    connection_status: "CONNECTED",
    is_simulated: true,
    lead_off_active: true,
    battery_percent: 82,
    battery_voltage: 4.0,
    last_seen: "2026-12-04T11:05:00Z",
    metadata_json: {},
    created_at: "2026-12-04T11:00:00Z",
    updated_at: "2026-12-04T11:05:00Z"
  };
  const event: MonitoringEventResponse = {
    id: 1,
    event_id: "evt_1",
    session_id: "sess_real",
    driver_id: "drv_1",
    device_id: "dev_1",
    timestamp: "2026-12-04T11:05:00Z",
    received_at: "2026-12-04T11:05:01Z",
    window_id: "win_01",
    window_index: 1,
    decision_state: "LIMITED_MONITORING",
    alert_level: "WARNING",
    explanation: "ECG lead-off active",
    contributing_modalities: ["VISION"],
    signal_quality: {
      camera_status: "GOOD",
      ecg_status: "LEAD_OFF",
      vision_usable: true,
      ecg_usable: false,
      face_detection_pct: 96.4,
      valid_rr_count: 0,
      ecg_flatline: true
    },
    model_outputs: {
      upstream_status: "PREDICTION_READY"
    },
    acknowledgement_status: "UNACKNOWLEDGED"
  };
  const alert: AlertResponse = {
    alert_id: "alt_1",
    event_id: "evt_1",
    session_id: "sess_real",
    driver_id: "drv_1",
    device_id: "dev_1",
    level: "HIGH_PRIORITY",
    decision_state: "FATIGUE_SUSPECTED",
    reason: "Sustained elevated PERCLOS",
    acknowledgement_status: "UNACKNOWLEDGED",
    acknowledged_by: null,
    acknowledged_at: null,
    resolved_by: null,
    resolved_at: null,
    resolution_notes: null,
    created_at: "2026-12-04T11:05:00Z",
    updated_at: "2026-12-04T11:05:00Z"
  };

  const ai = deriveAiMonitoringStatus({
    backendOnline: true,
    hasSelectedDriver: true,
    activeSession: session,
    device,
    latestEvent: event
  });
  assert.equal(ai.status, "PREDICTION_READY");
  assert.equal(ai.isActivePipeline, true);

  const face = deriveFaceDetectionStatus({
    backendOnline: true,
    activeSession: session,
    latestEvent: event
  });
  assert.equal(face.status, "FACE DETECTED");
  assert.equal(face.groundedInModule6, true);
  assert.equal(face.coveragePct, 96.4);

  const ecg = deriveEcgSensorStatus({
    backendOnline: true,
    device,
    latestEvent: event
  });
  assert.equal(ecg.status, "LEAD OFF");

  const guidance = buildDriverAlertGuidance({
    backendOnline: true,
    latestAlert: alert,
    latestEvent: event
  });
  assert.equal(guidance.severity, "HIGH_PRIORITY");
  assert.equal(guidance.acknowledgementStatus, "UNACKNOWLEDGED");
});
