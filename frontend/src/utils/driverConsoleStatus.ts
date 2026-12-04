import type { LocalBridgeConnectionState, LocalBridgeDerivedStatus } from "../services/localBridgeClient.ts";
import type {
  AlertResponse,
  DeviceResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api.ts";
import type { CameraPreviewStatus } from "./cameraController.ts";

export type AiMonitoringStatus =
  | "WARMING_UP"
  | "PROCESSING"
  | "PREDICTION_READY"
  | "INSUFFICIENT_DATA"
  | "SENSOR_UNAVAILABLE"
  | "INFERENCE_ERROR"
  | "DISCONNECTED"
  | "UNKNOWN"
  | "MONITORING STATUS UNAVAILABLE";

export type FaceDetectionStatus =
  | "FACE DETECTED"
  | "NO FACE DETECTED"
  | "UNAVAILABLE";

export type EcgSensorStatus =
  | "ECG CONNECTED"
  | "LEAD OFF"
  | "SENSOR UNAVAILABLE"
  | "DEVICE DISCONNECTED"
  | "UNKNOWN";

export type OverallMonitoringMode =
  | "PREVIEW ONLY"
  | "CAMERA STREAMING"
  | "AI PROCESSING"
  | "MULTIMODAL PROCESSING"
  | "INSUFFICIENT DATA"
  | "UNAVAILABLE";

export interface AiMonitoringSummary {
  status: AiMonitoringStatus;
  detail: string;
  sourceLabel: string;
  isActivePipeline: boolean;
}

export interface FaceDetectionSummary {
  status: FaceDetectionStatus;
  coveragePct: number | null;
  detail: string;
  groundedInModule6: boolean;
}

export interface EcgSensorSummary {
  status: EcgSensorStatus;
  validRrCount: number | null;
  detail: string;
}

export interface DriverAlertGuidance {
  headline: string;
  instruction: string;
  severity: "NORMAL" | "WARNING" | "HIGH_PRIORITY" | "SYSTEM" | "UNAVAILABLE";
  acknowledgementStatus: string | null;
  timestamp: string | null;
  decisionState: string | null;
}

const VALID_PIPELINE_STATES = new Set<AiMonitoringStatus>([
  "WARMING_UP",
  "PROCESSING",
  "PREDICTION_READY",
  "INSUFFICIENT_DATA",
  "SENSOR_UNAVAILABLE",
  "INFERENCE_ERROR"
]);

/**
 * Derive Module 6 vision/AI pipeline status prioritizing live Local Bridge
 * telemetry when connected, or Module 9 MonitoringEvent telemetry otherwise.
 */
export function deriveAiMonitoringStatus(params: {
  backendOnline: boolean;
  hasSelectedDriver: boolean;
  activeSession: SessionResponse | null;
  device: DeviceResponse | null;
  latestEvent: MonitoringEventResponse | null;
  bridgeState?: LocalBridgeConnectionState;
  bridgeStatus?: LocalBridgeDerivedStatus | null;
}): AiMonitoringSummary {
  const {
    backendOnline,
    hasSelectedDriver,
    activeSession,
    device,
    latestEvent,
    bridgeState = "NOT CONNECTED",
    bridgeStatus = null
  } = params;

  if (bridgeState === "CONNECTED" && bridgeStatus) {
    const rawPipe = (bridgeStatus.vision_pipeline_status || "UNKNOWN").toUpperCase();
    const camHealth = (bridgeStatus.camera_health || "").toUpperCase();
    let mapped: AiMonitoringStatus = VALID_PIPELINE_STATES.has(
      rawPipe as AiMonitoringStatus
    )
      ? (rawPipe as AiMonitoringStatus)
      : "UNKNOWN";
    if (!bridgeStatus.camera_worker_connected && camHealth === "UNAVAILABLE") {
      mapped = "SENSOR_UNAVAILABLE";
    }
    const frames = bridgeStatus.camera_frames_processed ?? 0;
    const active =
      Boolean(bridgeStatus.camera_worker_connected) &&
      frames > 0 &&
      (mapped === "WARMING_UP" ||
        mapped === "PROCESSING" ||
        mapped === "PREDICTION_READY");

    return {
      status: mapped,
      detail: bridgeStatus.camera_worker_connected
        ? `Module 6 CameraWorker processing local frames (${frames} processed, ${
            bridgeStatus.camera_measured_fps ?? 0
          } FPS).`
        : "Local bridge connected — waiting for Module 6 CameraWorker to process incoming frames.",
      sourceLabel: "Local Module 6 Bridge",
      isActivePipeline: active
    };
  }

  if (!backendOnline) {
    return {
      status: "MONITORING STATUS UNAVAILABLE",
      detail:
        "DriveAlert backend and local bridge are unavailable. Browser camera preview alone does not run AI monitoring.",
      sourceLabel: "Offline",
      isActivePipeline: false
    };
  }

  if (!hasSelectedDriver) {
    return {
      status: "MONITORING STATUS UNAVAILABLE",
      detail:
        "Start Local Bridge monitoring or select a registered driver to view Module 6/7/9 telemetry.",
      sourceLabel: "No driver selected",
      isActivePipeline: false
    };
  }

  if (device && (device.connection_status || "").toUpperCase() === "DISCONNECTED") {
    return {
      status: "DISCONNECTED",
      detail: `Linked monitoring unit ${device.device_id} reports DISCONNECTED.`,
      sourceLabel: `Device ${device.device_id}`,
      isActivePipeline: false
    };
  }

  if (device && (device.connection_status || "").toUpperCase() === "ERROR") {
    return {
      status: "SENSOR_UNAVAILABLE",
      detail: `Linked monitoring unit ${device.device_id} reports an ERROR state.`,
      sourceLabel: `Device ${device.device_id}`,
      isActivePipeline: false
    };
  }

  if (!activeSession) {
    return {
      status: "MONITORING STATUS UNAVAILABLE",
      detail:
        "No active monitoring session found in Module 9 for this driver.",
      sourceLabel: "No active session",
      isActivePipeline: false
    };
  }

  if (!latestEvent) {
    return {
      status: "UNKNOWN",
      detail: `Active session ${activeSession.session_id} exists, awaiting first monitoring event from pipeline.`,
      sourceLabel: `Session ${activeSession.session_id}`,
      isActivePipeline: false
    };
  }

  const upstreamRaw = latestEvent.model_outputs?.upstream_status;
  if (typeof upstreamRaw === "string") {
    const upper = upstreamRaw.toUpperCase();
    if (upper === "OK") {
      return {
        status: "PREDICTION_READY",
        detail: `Monitoring event ${latestEvent.event_id} reported nominal upstream state.`,
        sourceLabel: `Event ${latestEvent.window_id || latestEvent.event_id}`,
        isActivePipeline: true
      };
    }
    const normalized = upper as AiMonitoringStatus;
    if (VALID_PIPELINE_STATES.has(normalized)) {
      const active =
        normalized === "PREDICTION_READY" ||
        normalized === "PROCESSING" ||
        normalized === "WARMING_UP";
      return {
        status: normalized,
        detail: `Pipeline status '${normalized}' reported by event ${latestEvent.event_id}.`,
        sourceLabel: `Event ${latestEvent.window_id || latestEvent.event_id}`,
        isActivePipeline: active
      };
    }
  }

  const decisionState = (latestEvent.decision_state || "").toUpperCase();
  if (decisionState === "SENSOR_UNAVAILABLE") {
    return {
      status: "SENSOR_UNAVAILABLE",
      detail: latestEvent.explanation || "Upstream sensor reported unavailable.",
      sourceLabel: `Event ${latestEvent.event_id}`,
      isActivePipeline: false
    };
  }
  if (decisionState === "INSUFFICIENT_DATA") {
    return {
      status: "INSUFFICIENT_DATA",
      detail:
        latestEvent.explanation || "Insufficient quality-checked window data.",
      sourceLabel: `Event ${latestEvent.event_id}`,
      isActivePipeline: false
    };
  }

  return {
    status: "UNKNOWN",
    detail:
      "Monitoring event present, but upstream Module 6 pipeline status field is missing.",
    sourceLabel: `Event ${latestEvent.event_id}`,
    isActivePipeline: false
  };
}

/**
 * Derive face detection state strictly from Module 2/6 telemetry (via Local Bridge
 * or Module 9 signal_quality). Never runs browser-side duplicate inference.
 */
export function deriveFaceDetectionStatus(params: {
  backendOnline: boolean;
  activeSession: SessionResponse | null;
  latestEvent: MonitoringEventResponse | null;
  bridgeState?: LocalBridgeConnectionState;
  bridgeStatus?: LocalBridgeDerivedStatus | null;
}): FaceDetectionSummary {
  const {
    backendOnline,
    activeSession,
    latestEvent,
    bridgeState = "NOT CONNECTED",
    bridgeStatus = null
  } = params;

  if (
    bridgeState === "CONNECTED" &&
    bridgeStatus &&
    bridgeStatus.camera_worker_connected
  ) {
    if (bridgeStatus.face_detected === true) {
      return {
        status: "FACE DETECTED",
        coveragePct: bridgeStatus.face_present_pct ?? null,
        detail:
          bridgeStatus.face_present_pct !== null &&
          bridgeStatus.face_present_pct !== undefined
            ? `Module 2/6 confirmed face (${bridgeStatus.face_present_pct.toFixed(
                1
              )}% recent window coverage).`
            : "Module 2/6 confirmed facial landmarks on latest frame.",
        groundedInModule6: true
      };
    }
    if (bridgeStatus.face_detected === false) {
      return {
        status: "NO FACE DETECTED",
        coveragePct: bridgeStatus.face_present_pct ?? 0,
        detail:
          "Module 2/6 processed frame cleanly — no face detected in current frame.",
        groundedInModule6: true
      };
    }
  }

  if (!backendOnline || !activeSession || !latestEvent) {
    return {
      status: "UNAVAILABLE",
      coveragePct: null,
      detail:
        "Awaiting Module 6 telemetry (connect local bridge or active session). Browser preview alone never performs face detection.",
      groundedInModule6: false
    };
  }

  const sig = latestEvent.signal_quality || {};
  const rawPct = sig.face_detection_pct;
  const cameraStatus =
    typeof sig.camera_status === "string"
      ? sig.camera_status.toUpperCase()
      : null;
  const visionUsable = sig.vision_usable;

  if (cameraStatus === "UNAVAILABLE") {
    return {
      status: "UNAVAILABLE",
      coveragePct: null,
      detail: "Module 6 camera worker reported UNAVAILABLE.",
      groundedInModule6: true
    };
  }

  if (typeof rawPct === "number" && Number.isFinite(rawPct)) {
    if (rawPct > 0 && visionUsable !== false) {
      return {
        status: "FACE DETECTED",
        coveragePct: rawPct,
        detail: `Reported by Module 6 telemetry (${rawPct.toFixed(
          1
        )}% window face coverage).`,
        groundedInModule6: true
      };
    }
    return {
      status: "NO FACE DETECTED",
      coveragePct: rawPct,
      detail: `Module 6 reported low/zero face coverage (${rawPct.toFixed(
        1
      )}%).`,
      groundedInModule6: true
    };
  }

  return {
    status: "UNAVAILABLE",
    coveragePct: null,
    detail:
      "Latest monitoring event has no Module 6 face_detection_pct telemetry.",
    groundedInModule6: false
  };
}

/**
 * Derive ECG / hardware sensor state strictly from Module 9 Device, bridge ECG status,
 * or MonitoringEvent signal_quality fields.
 */
export function deriveEcgSensorStatus(params: {
  backendOnline: boolean;
  device: DeviceResponse | null;
  latestEvent: MonitoringEventResponse | null;
  bridgeState?: LocalBridgeConnectionState;
  bridgeStatus?: LocalBridgeDerivedStatus | null;
}): EcgSensorSummary {
  const {
    backendOnline,
    device,
    latestEvent,
    bridgeState = "NOT CONNECTED",
    bridgeStatus = null
  } = params;

  if (bridgeState === "CONNECTED" && bridgeStatus && !device) {
    return {
      status: bridgeStatus.ecg_connected ? "ECG CONNECTED" : "SENSOR UNAVAILABLE",
      validRrCount: null,
      detail: bridgeStatus.ecg_connected
        ? "ECG worker connected in local multimodal bridge."
        : `Local bridge running vision-only (ECG status: ${
            bridgeStatus.ecg_health || "UNAVAILABLE"
          }).`
    };
  }

  if (!backendOnline) {
    return {
      status: "SENSOR UNAVAILABLE",
      validRrCount: null,
      detail: "Backend unreachable — live ECG device health unavailable."
    };
  }

  if (!device) {
    return {
      status: "UNKNOWN",
      validRrCount: null,
      detail: "No ECG monitoring device is linked to this driver or active session."
    };
  }

  const conn = (device.connection_status || "").toUpperCase();
  if (conn === "DISCONNECTED") {
    return {
      status: "DEVICE DISCONNECTED",
      validRrCount: null,
      detail: `Device ${device.device_id} is DISCONNECTED.`
    };
  }

  if (conn === "ERROR") {
    return {
      status: "SENSOR UNAVAILABLE",
      validRrCount: null,
      detail: `Device ${device.device_id} is in ERROR state.`
    };
  }

  const sig = latestEvent?.signal_quality || {};
  const ecgStatus =
    typeof sig.ecg_status === "string" ? sig.ecg_status.toUpperCase() : null;
  const ecgFlatline = sig.ecg_flatline === true;
  const ecgUsable = sig.ecg_usable;
  const validRr =
    typeof sig.valid_rr_count === "number" && Number.isFinite(sig.valid_rr_count)
      ? sig.valid_rr_count
      : null;

  if (device.lead_off_active || ecgStatus === "LEAD_OFF" || ecgFlatline) {
    return {
      status: "LEAD OFF",
      validRrCount: validRr,
      detail:
        "ECG electrode lead-off or flatline flagged by device/signal quality."
    };
  }

  if (ecgStatus === "UNAVAILABLE" || ecgUsable === false) {
    return {
      status: "SENSOR UNAVAILABLE",
      validRrCount: validRr,
      detail: "ECG signal reported unavailable or unusable in latest window."
    };
  }

  if (conn === "CONNECTED") {
    return {
      status: "ECG CONNECTED",
      validRrCount: validRr,
      detail: `Device ${device.device_id} connected (${
        device.is_simulated ? "SIMULATED" : "HARDWARE"
      } source).`
    };
  }

  return {
    status: "UNKNOWN",
    validRrCount: validRr,
    detail: `Device ${device.device_id} status: ${device.connection_status}.`
  };
}

/**
 * Derive honest top-level MONITORING state separating PREVIEW ONLY,
 * CAMERA STREAMING, AI PROCESSING, and MULTIMODAL PROCESSING.
 */
export function deriveOverallMonitoringMode(params: {
  cameraStatus: CameraPreviewStatus;
  bridgeState: LocalBridgeConnectionState;
  bridgeStatus: LocalBridgeDerivedStatus | null;
  aiMonitoring: AiMonitoringSummary;
  ecgSensor: EcgSensorSummary;
}): OverallMonitoringMode {
  const { cameraStatus, bridgeState, bridgeStatus, aiMonitoring, ecgSensor } =
    params;

  if (aiMonitoring.status === "INSUFFICIENT_DATA") {
    return "INSUFFICIENT DATA";
  }

  if (bridgeState === "CONNECTED") {
    const framesProcessed = bridgeStatus?.camera_frames_processed ?? 0;
    const visionConfirmed =
      Boolean(bridgeStatus?.camera_worker_connected) && framesProcessed > 0;

    if (visionConfirmed) {
      const hasEcg =
        Boolean(bridgeStatus?.ecg_connected) ||
        ecgSensor.status === "ECG CONNECTED";
      return hasEcg ? "MULTIMODAL PROCESSING" : "AI PROCESSING";
    }
    return "CAMERA STREAMING";
  }

  if (aiMonitoring.isActivePipeline) {
    return ecgSensor.status === "ECG CONNECTED"
      ? "MULTIMODAL PROCESSING"
      : "AI PROCESSING";
  }

  if (cameraStatus === "CONNECTED") {
    return "PREVIEW ONLY";
  }

  return "UNAVAILABLE";
}

export function buildDriverAlertGuidance(params: {
  backendOnline: boolean;
  latestAlert: AlertResponse | null;
  latestEvent: MonitoringEventResponse | null;
}): DriverAlertGuidance {
  const { backendOnline, latestAlert, latestEvent } = params;

  if (!backendOnline) {
    return {
      headline: "Fleet Backend Offline",
      instruction:
        "Module 9 fleet alerts are unreachable while offline. Rely on standard safe driving practices.",
      severity: "UNAVAILABLE",
      acknowledgementStatus: null,
      timestamp: null,
      decisionState: null
    };
  }

  if (latestAlert && latestAlert.acknowledgement_status !== "RESOLVED") {
    const lvl = (latestAlert.level || "WARNING").toUpperCase();
    if (lvl === "HIGH_PRIORITY") {
      return {
        headline: "High-Priority Fatigue Review Alert",
        instruction:
          "Pull over at the nearest safe location and take a rest break. Prototype alerts require human caution and manager review.",
        severity: "HIGH_PRIORITY",
        acknowledgementStatus: latestAlert.acknowledgement_status,
        timestamp: latestAlert.created_at,
        decisionState: latestAlert.decision_state
      };
    }
    if (lvl === "SYSTEM") {
      return {
        headline: "System / Sensor Attention Needed",
        instruction:
          "Sensor telemetry reported a system issue. Check camera framing and ECG lead placement only when safely parked.",
        severity: "SYSTEM",
        acknowledgementStatus: latestAlert.acknowledgement_status,
        timestamp: latestAlert.created_at,
        decisionState: latestAlert.decision_state
      };
    }
    return {
      headline: "Monitoring Warning Issued",
      instruction:
        latestAlert.reason ||
        "Experimental prototype flagged an attention warning. Stay alert and schedule a rest stop if fatigued.",
      severity: "WARNING",
      acknowledgementStatus: latestAlert.acknowledgement_status,
      timestamp: latestAlert.created_at,
      decisionState: latestAlert.decision_state
    };
  }

  if (latestEvent) {
    return {
      headline: "No Open Alerts",
      instruction:
        "No unresolved alerts recorded in Module 9. Experimental prototype output does not guarantee alertness or fitness to drive.",
      severity: "NORMAL",
      acknowledgementStatus: latestAlert?.acknowledgement_status ?? null,
      timestamp: latestEvent.timestamp,
      decisionState: latestEvent.decision_state
    };
  }

  return {
    headline: "No Active Alerts",
    instruction:
      "No open fatigue or system alerts found. Telemetry awaits an active monitoring session.",
    severity: "NORMAL",
    acknowledgementStatus: null,
    timestamp: null,
    decisionState: null
  };
}
