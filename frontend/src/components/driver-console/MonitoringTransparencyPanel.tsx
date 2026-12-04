import {
  Activity,
  Cable,
  Cpu,
  Radio,
  UserCheck
} from "lucide-react";

import type { LocalBridgeConnectionState } from "../../services/localBridgeClient";
import type { DriverResponse, SessionResponse } from "../../types/api";
import type { CameraPreviewStatus } from "../../utils/cameraController";
import type {
  AiMonitoringSummary,
  OverallMonitoringMode
} from "../../utils/driverConsoleStatus";
import { formatTimestampShort } from "../../utils/formatters";
import { StatusBadge, type BadgeTone } from "../StatusBadge";

interface MonitoringTransparencyPanelProps {
  cameraStatus: CameraPreviewStatus;
  hasStartedCamera: boolean;
  bridgeState: LocalBridgeConnectionState;
  monitoringMode: OverallMonitoringMode;
  aiMonitoring: AiMonitoringSummary;
  drivers: DriverResponse[];
  selectedDriverId: string;
  onSelectDriver: (driverId: string) => void;
  selectedDriver: DriverResponse | null;
  activeSession: SessionResponse | null;
  backendOnline: boolean;
  loading: boolean;
}

function getAiTone(summary: AiMonitoringSummary): BadgeTone {
  switch (summary.status) {
    case "PREDICTION_READY":
    case "PROCESSING":
      return "success";
    case "WARMING_UP":
      return "info";
    case "INSUFFICIENT_DATA":
      return "warning";
    case "SENSOR_UNAVAILABLE":
    case "INFERENCE_ERROR":
    case "DISCONNECTED":
      return "danger";
    default:
      return "neutral";
  }
}

function getMonitoringTone(mode: OverallMonitoringMode): BadgeTone {
  switch (mode) {
    case "MULTIMODAL PROCESSING":
    case "AI PROCESSING":
      return "success";
    case "CAMERA STREAMING":
    case "PREVIEW ONLY":
      return "info";
    case "INSUFFICIENT DATA":
      return "warning";
    default:
      return "neutral";
  }
}

export function MonitoringTransparencyPanel({
  cameraStatus,
  hasStartedCamera,
  bridgeState,
  monitoringMode,
  aiMonitoring,
  drivers,
  selectedDriverId,
  onSelectDriver,
  selectedDriver,
  activeSession,
  backendOnline,
  loading
}: MonitoringTransparencyPanelProps) {
  const camDisplay =
    cameraStatus === "STOPPED" && !hasStartedCamera
      ? "STOPPED"
      : cameraStatus;

  return (
    <section className="panel-surface flex flex-col justify-between rounded-xl p-5">
      <div className="space-y-3.5">
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-cyan-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Monitoring Transparency
              </h2>
            </div>
            <StatusBadge
              label={monitoringMode}
              tone={getMonitoringTone(monitoringMode)}
              mono
            />
          </div>
          <p className="mt-0.5 text-xs text-slate-400">
            Separate verified indicators across browser camera, loopback
            bridge, Module 6 vision pipeline, and fleet backend.
          </p>
        </div>

        {/* Driver Identity */}
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <label
              htmlFor="driver-console-selector"
              className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400"
            >
              <UserCheck className="h-3.5 w-3.5 text-blue-400" />
              <span>Driver Identity (Local Prototype)</span>
            </label>
            <StatusBadge
              label={backendOnline ? "API CONNECTED" : "API OFFLINE"}
              tone={backendOnline ? "success" : "danger"}
              showDot={false}
              mono
            />
          </div>

          <select
            id="driver-console-selector"
            value={selectedDriverId}
            onChange={(e) => onSelectDriver(e.target.value)}
            disabled={!backendOnline || drivers.length === 0}
            className="w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-1.5 text-xs text-slate-100 focus:border-blue-500 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
          >
            <option value="">
              {loading
                ? "Loading registered drivers..."
                : !backendOnline
                  ? "Backend offline — no drivers available"
                  : drivers.length === 0
                    ? "No registered drivers in backend"
                    : "Select registered driver..."}
            </option>
            {drivers.map((drv) => (
              <option key={drv.driver_id} value={drv.driver_id}>
                {drv.full_name} ({drv.employee_code})
              </option>
            ))}
          </select>

          {selectedDriver && (
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
              <span className="font-mono">
                Vehicle: {selectedDriver.vehicle_id || "Unassigned"}
              </span>
              <StatusBadge label={selectedDriver.shift_status} />
            </div>
          )}
        </div>

        {/* Camera & Local Bridge Grid */}
        <div className="grid grid-cols-2 gap-2.5">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Camera
            </p>
            <div className="mt-1.5">
              <StatusBadge
                label={camDisplay}
                tone={
                  cameraStatus === "CONNECTED"
                    ? "success"
                    : cameraStatus === "PERMISSION_DENIED" ||
                        cameraStatus === "DISCONNECTED"
                      ? "danger"
                      : cameraStatus === "UNAVAILABLE"
                        ? "warning"
                        : cameraStatus === "CONNECTING"
                          ? "info"
                          : "neutral"
                }
                mono
              />
            </div>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <p className="flex items-center gap-1 text-[10px] font-medium uppercase tracking-wider text-slate-400">
              <Cable className="h-3 w-3 text-cyan-400" />
              <span>Local Bridge</span>
            </p>
            <div className="mt-1.5">
              <StatusBadge
                label={bridgeState}
                tone={
                  bridgeState === "CONNECTED"
                    ? "success"
                    : bridgeState === "CONNECTING"
                      ? "info"
                      : bridgeState === "ERROR"
                        ? "danger"
                        : "neutral"
                }
                mono
              />
            </div>
          </div>
        </div>

        {/* Vision Pipeline Status */}
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center justify-between gap-2">
            <p className="text-[11px] font-medium uppercase tracking-wider text-slate-400">
              Vision Pipeline (Module 6)
            </p>
            <Radio
              className={`h-3.5 w-3.5 ${
                aiMonitoring.isActivePipeline
                  ? "text-emerald-400"
                  : "text-slate-500"
              }`}
            />
          </div>
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
            <StatusBadge
              label={aiMonitoring.status}
              tone={getAiTone(aiMonitoring)}
              mono
            />
            <span className="font-mono text-[11px] text-slate-500">
              {aiMonitoring.sourceLabel}
            </span>
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
            {aiMonitoring.detail}
          </p>
        </div>

        {/* Active Session Context */}
        <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">
            <Cpu className="h-3.5 w-3.5 text-cyan-400" />
            <span>Active Monitoring Session</span>
          </div>
          {activeSession ? (
            <div className="mt-1.5 space-y-1 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-mono text-slate-200">
                  {activeSession.session_id}
                </span>
                <StatusBadge label={activeSession.status} />
              </div>
              <p className="font-mono text-[11px] text-slate-400">
                Started: {formatTimestampShort(activeSession.started_at)}
              </p>
            </div>
          ) : (
            <p className="mt-1.5 text-xs text-slate-400">
              {selectedDriver
                ? "No active Module 9 session linked to this driver."
                : "Select a driver above to inspect session context."}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
