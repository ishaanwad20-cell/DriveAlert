import { Lock, RefreshCw, ShieldAlert } from "lucide-react";

import { BrandMark } from "../components/BrandMark";
import { PageHeader } from "../components/PageHeader";
import { ErrorState } from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { DriverSensorCardsRow } from "../components/driver-console/DriverSensorCardsRow";
import { LocalCameraPreviewPanel } from "../components/driver-console/LocalCameraPreviewPanel";
import { MonitoringTransparencyPanel } from "../components/driver-console/MonitoringTransparencyPanel";
import { useDriverConsoleTelemetry } from "../hooks/useDriverConsoleTelemetry";
import { useLocalBridgeMonitoring } from "../hooks/useLocalBridgeMonitoring";
import { useLocalCameraPreview } from "../hooks/useLocalCameraPreview";
import { formatTimestampShort } from "../utils/formatters";

export function DriverConsolePage() {
  const camera = useLocalCameraPreview();
  const bridge = useLocalBridgeMonitoring({
    videoRef: camera.videoRef,
    cameraHasActiveStream: camera.hasActiveStream,
    startCamera: camera.startCamera
  });
  const telemetry = useDriverConsoleTelemetry({
    cameraStatus: camera.status,
    bridgeState: bridge.bridgeState,
    bridgeStatus: bridge.bridgeStatus
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Driver Console"
        description="Driver-facing self-view with optional loopback pairing to Python Module 6 vision processing. Camera video never leaves localhost."
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="hidden items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/60 px-2.5 py-1 sm:flex">
              <BrandMark />
            </div>

            <StatusBadge
              label={telemetry.backendOnline ? "API LIVE" : "BACKEND OFFLINE"}
              tone={telemetry.backendOnline ? "success" : "danger"}
              mono
            />

            <StatusBadge
              label={
                telemetry.wsConnectionState === "CONNECTED"
                  ? "WS LIVE"
                  : `WS ${telemetry.wsConnectionState}`
              }
              tone={
                telemetry.wsConnectionState === "CONNECTED"
                  ? "success"
                  : telemetry.wsConnectionState === "ERROR"
                    ? "danger"
                    : "warning"
              }
              mono
            />

            <span className="font-mono text-xs text-slate-400 tabular-nums">
              {formatTimestampShort(telemetry.lastRefreshedIso)}
            </span>

            <button
              type="button"
              onClick={() => void telemetry.refresh()}
              disabled={telemetry.refreshing}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${
                  telemetry.refreshing ? "animate-spin" : ""
                }`}
              />
              <span>Refresh Status</span>
            </button>
          </div>
        }
      />

      {!telemetry.backendOnline && telemetry.errorMessage && (
        <ErrorState
          title="Fleet Backend Unreachable — Module 9 Telemetry Unavailable"
          message={`${telemetry.errorMessage}. Local camera preview and local Module 6 bridge remain usable independently, while fleet alerts cannot be fetched.`}
          onRetry={() => void telemetry.refresh()}
        />
      )}

      {/* Main Split: Large Camera Preview + Adjacent Transparency Panel */}
      <div className="grid gap-5 lg:grid-cols-12">
        <div className="lg:col-span-7 xl:col-span-8">
          <LocalCameraPreviewPanel
            videoRef={camera.videoRef}
            status={camera.status}
            hasStartedOnce={camera.hasStartedOnce}
            hasActiveStream={camera.hasActiveStream}
            errorMessage={camera.errorMessage}
            onStartCamera={() => void camera.startCamera()}
            onStopCamera={camera.stopCamera}
            bridgeState={bridge.bridgeState}
            bridgeStatus={bridge.bridgeStatus}
            bridgeError={bridge.bridgeError}
            onStartMonitoring={(token) => void bridge.startMonitoring(token)}
            onStopMonitoring={bridge.stopMonitoring}
          />
        </div>

        <div className="lg:col-span-5 xl:col-span-4">
          <MonitoringTransparencyPanel
            cameraStatus={camera.status}
            hasStartedCamera={camera.hasStartedOnce}
            bridgeState={bridge.bridgeState}
            monitoringMode={telemetry.monitoringMode}
            aiMonitoring={telemetry.aiMonitoring}
            drivers={telemetry.drivers}
            selectedDriverId={telemetry.selectedDriverId}
            onSelectDriver={telemetry.setSelectedDriverId}
            selectedDriver={telemetry.selectedDriver}
            activeSession={telemetry.activeSession}
            backendOnline={telemetry.backendOnline}
            loading={telemetry.loading}
          />
        </div>
      </div>

      {/* Bottom: Face Detection, ECG Sensor, and Latest Decision/Alert */}
      <DriverSensorCardsRow
        faceDetection={telemetry.faceDetection}
        ecgSensor={telemetry.ecgSensor}
        device={telemetry.device}
        latestEvent={telemetry.latestEvent}
        latestAlert={telemetry.latestAlert}
        alertGuidance={telemetry.alertGuidance}
        bridgeStatus={bridge.bridgeStatus}
      />

      {/* Driver Privacy & Clinical Safety Boundaries */}
      <footer className="flex flex-col gap-2 rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-3 text-[11px] text-slate-400 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2">
          <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>
            Privacy guarantee: browser camera video only leaves the browser over
            127.0.0.1 to your local Module 6 process and is never uploaded or
            persisted.
          </span>
        </div>
        <div className="flex items-start gap-2 font-mono text-slate-500">
          <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>
            Experimental prototype output — does not assess medical safety or
            fitness to drive.
          </span>
        </div>
      </footer>
    </div>
  );
}
