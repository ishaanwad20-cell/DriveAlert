import {
  AlertTriangle,
  Eye,
  HeartPulse,
  ShieldCheck
} from "lucide-react";

import { StatusBadge, type BadgeTone } from "../StatusBadge";
import type { LocalBridgeDerivedStatus } from "../../services/localBridgeClient";
import type { AlertResponse, DeviceResponse, MonitoringEventResponse } from "../../types/api";
import type {
  DriverAlertGuidance,
  EcgSensorSummary,
  FaceDetectionSummary
} from "../../utils/driverConsoleStatus";
import { formatTimestampShort } from "../../utils/formatters";

interface DriverSensorCardsRowProps {
  faceDetection: FaceDetectionSummary;
  ecgSensor: EcgSensorSummary;
  device: DeviceResponse | null;
  latestEvent: MonitoringEventResponse | null;
  latestAlert: AlertResponse | null;
  alertGuidance: DriverAlertGuidance;
  bridgeStatus?: LocalBridgeDerivedStatus | null;
}

function getFaceTone(status: FaceDetectionSummary["status"]): BadgeTone {
  switch (status) {
    case "FACE DETECTED":
      return "success";
    case "NO FACE DETECTED":
      return "warning";
    default:
      return "neutral";
  }
}

function getEcgTone(status: EcgSensorSummary["status"]): BadgeTone {
  switch (status) {
    case "ECG CONNECTED":
      return "success";
    case "LEAD OFF":
      return "warning";
    case "DEVICE DISCONNECTED":
    case "SENSOR UNAVAILABLE":
      return "danger";
    default:
      return "neutral";
  }
}

function getGuidanceTone(
  severity: DriverAlertGuidance["severity"]
): BadgeTone {
  switch (severity) {
    case "HIGH_PRIORITY":
    case "SYSTEM":
      return "danger";
    case "WARNING":
      return "warning";
    case "NORMAL":
      return "success";
    default:
      return "neutral";
  }
}

export function DriverSensorCardsRow({
  faceDetection,
  ecgSensor,
  device,
  latestEvent,
  latestAlert,
  alertGuidance,
  bridgeStatus
}: DriverSensorCardsRowProps) {
  const derived = bridgeStatus?.derived_metrics ?? null;
  return (
    <section className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
      {/* Face Detection Card */}
      <div className="panel-surface rounded-xl p-5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Eye className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Face Detection
            </h3>
          </div>
          <StatusBadge
            label={faceDetection.status}
            tone={getFaceTone(faceDetection.status)}
            mono
          />
        </div>

        <p className="mt-3 text-xs leading-relaxed text-slate-300">
          {faceDetection.detail}
        </p>

        <div className="mt-4 space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/50 px-3 py-2 font-mono text-[11px] text-slate-400">
          <div>
            {faceDetection.groundedInModule6 &&
            faceDetection.coveragePct !== null
              ? `Module 6 coverage: ${faceDetection.coveragePct.toFixed(1)}%`
              : "Status: Awaiting Module 6 vision telemetry"}
          </div>
          {derived && (
            <div className="text-slate-300">
              EAR: {derived.ear ?? "—"} · MAR: {derived.mar ?? "—"} · PERCLOS:{" "}
              {derived.perclos_pct ?? "—"}% · Blinks/m:{" "}
              {derived.blink_rate_bpm ?? "—"}
            </div>
          )}
        </div>
      </div>

      {/* ECG & Sensor Card */}
      <div className="panel-surface rounded-xl p-5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <HeartPulse className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              ECG & Sensor Status
            </h3>
          </div>
          <StatusBadge
            label={ecgSensor.status}
            tone={getEcgTone(ecgSensor.status)}
            mono
          />
        </div>

        <p className="mt-3 text-xs leading-relaxed text-slate-300">
          {ecgSensor.detail}
        </p>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-900/50 px-3 py-2 font-mono text-[11px] text-slate-400">
          <span>
            Device: {device ? device.device_id : "None linked"}
            {device?.is_simulated ? " (SIMULATED)" : ""}
          </span>
          <span>
            {ecgSensor.validRrCount !== null
              ? `Valid RR: ${ecgSensor.validRrCount}`
              : "HRV metrics unavailable"}
          </span>
        </div>
      </div>

      {/* Latest Decision & Alert Panel */}
      <div className="panel-surface rounded-xl p-5 md:col-span-2 xl:col-span-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {alertGuidance.severity === "HIGH_PRIORITY" ||
            alertGuidance.severity === "WARNING" ||
            alertGuidance.severity === "SYSTEM" ? (
              <AlertTriangle className="h-4 w-4 text-amber-400" />
            ) : (
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
            )}
            <h3 className="text-sm font-semibold text-slate-100">
              Decision & Alert Guidance
            </h3>
          </div>
          <StatusBadge
            label={
              latestAlert && latestAlert.acknowledgement_status !== "RESOLVED"
                ? latestAlert.level
                : alertGuidance.severity
            }
            tone={getGuidanceTone(alertGuidance.severity)}
            mono
          />
        </div>

        <p className="mt-3 text-sm font-medium text-slate-100">
          {alertGuidance.headline}
        </p>
        <p className="mt-1 text-xs leading-relaxed text-slate-300">
          {alertGuidance.instruction}
        </p>

        <div className="mt-4 space-y-1.5 rounded-lg border border-slate-800/80 bg-slate-900/50 px-3 py-2.5 font-mono text-[11px] text-slate-400">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              Decision: {latestEvent?.decision_state || alertGuidance.decisionState || "UNAVAILABLE"}
            </span>
            <span>
              Ack: {alertGuidance.acknowledgementStatus || "NONE"}
            </span>
          </div>
          <div>
            Timestamp: {formatTimestampShort(alertGuidance.timestamp)}
          </div>
        </div>
      </div>
    </section>
  );
}
