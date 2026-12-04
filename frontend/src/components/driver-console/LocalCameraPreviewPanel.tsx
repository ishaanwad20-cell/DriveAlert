import { useState, type RefObject } from "react";
import {
  Activity,
  Camera,
  CameraOff,
  KeyRound,
  Lock,
  Play,
  ShieldAlert,
  Square,
  Video,
  VideoOff
} from "lucide-react";

import type {
  LocalBridgeConnectionState,
  LocalBridgeDerivedStatus
} from "../../services/localBridgeClient";
import type { CameraPreviewStatus } from "../../utils/cameraController";
import { StatusBadge, type BadgeTone } from "../StatusBadge";

interface LocalCameraPreviewPanelProps {
  videoRef: RefObject<HTMLVideoElement>;
  status: CameraPreviewStatus;
  hasStartedOnce: boolean;
  hasActiveStream: boolean;
  errorMessage: string | null;
  onStartCamera: () => void;
  onStopCamera: () => void;
  bridgeState: LocalBridgeConnectionState;
  bridgeStatus: LocalBridgeDerivedStatus | null;
  bridgeError: string | null;
  onStartMonitoring: (token: string) => void;
  onStopMonitoring: () => void;
}

function getCameraBadgeTone(status: CameraPreviewStatus): BadgeTone {
  switch (status) {
    case "CONNECTED":
      return "success";
    case "CONNECTING":
      return "info";
    case "PERMISSION_DENIED":
    case "DISCONNECTED":
      return "danger";
    case "UNAVAILABLE":
      return "warning";
    default:
      return "neutral";
  }
}

function getBridgeBadgeTone(state: LocalBridgeConnectionState): BadgeTone {
  switch (state) {
    case "CONNECTED":
      return "success";
    case "CONNECTING":
      return "info";
    case "ERROR":
      return "danger";
    default:
      return "neutral";
  }
}

export function LocalCameraPreviewPanel({
  videoRef,
  status,
  hasStartedOnce,
  hasActiveStream,
  errorMessage,
  onStartCamera,
  onStopCamera,
  bridgeState,
  bridgeStatus,
  bridgeError,
  onStartMonitoring,
  onStopMonitoring
}: LocalCameraPreviewPanelProps) {
  const [pairingToken, setPairingToken] = useState<string>("");
  const displayLabel =
    status === "STOPPED" && !hasStartedOnce ? "NOT STARTED" : status;

  return (
    <section className="panel-surface flex flex-col justify-between rounded-xl p-5">
      <div>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Camera className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Driver Self-View
            </h2>
            <StatusBadge
              label="LOCAL CAMERA PREVIEW"
              tone="info"
              showDot={false}
              mono
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              label={`CAM ${displayLabel}`}
              tone={getCameraBadgeTone(status)}
              mono
            />
            <StatusBadge
              label={`BRIDGE ${bridgeState}`}
              tone={getBridgeBadgeTone(bridgeState)}
              mono
            />
          </div>
        </div>

        {/* Large responsive muted local video container */}
        <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-slate-800 bg-[#060912]">
          <video
            ref={videoRef}
            muted
            autoPlay
            playsInline
            className={`h-full w-full -scale-x-100 object-cover transition-opacity duration-200 ${
              hasActiveStream ? "opacity-100" : "opacity-0"
            }`}
          />

          {hasActiveStream && (
            <div className="pointer-events-none absolute left-3 top-3 flex flex-wrap items-center gap-2 rounded-md border border-emerald-500/40 bg-slate-950/80 px-2.5 py-1 text-[11px] font-medium text-emerald-300 backdrop-blur-sm">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              <span>
                {bridgeState === "CONNECTED"
                  ? `LOOPBACK STREAM ACTIVE (${bridgeStatus?.accepted_frames ?? 0} frames · 127.0.0.1 only)`
                  : "LOCAL CAMERA PREVIEW — NOT STREAMING"}
              </span>
            </div>
          )}

          {!hasActiveStream && (
            <div className="absolute inset-0 flex flex-col items-center justify-center p-6 text-center">
              {status === "CONNECTING" ? (
                <>
                  <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-blue-500/35 bg-blue-500/15 text-blue-300">
                    <Video className="h-6 w-6 animate-pulse" />
                  </div>
                  <h3 className="text-base font-semibold text-slate-100">
                    Waiting for Browser Camera Permission
                  </h3>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-400">
                    Confirm camera access in your browser prompt. Video remains
                    strictly inside this loopback machine.
                  </p>
                </>
              ) : status === "PERMISSION_DENIED" ? (
                <>
                  <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-rose-500/35 bg-rose-500/15 text-rose-300">
                    <ShieldAlert className="h-6 w-6" />
                  </div>
                  <h3 className="text-base font-semibold text-rose-200">
                    Camera Permission Denied
                  </h3>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-300">
                    {errorMessage}
                  </p>
                </>
              ) : status === "UNAVAILABLE" || status === "DISCONNECTED" ? (
                <>
                  <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-amber-500/35 bg-amber-500/15 text-amber-300">
                    <VideoOff className="h-6 w-6" />
                  </div>
                  <h3 className="text-base font-semibold text-amber-200">
                    {status === "DISCONNECTED"
                      ? "Camera Disconnected"
                      : "Camera Unavailable"}
                  </h3>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-300">
                    {errorMessage ||
                      "No active front-facing camera feed could be opened."}
                  </p>
                </>
              ) : (
                <>
                  <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-slate-700 bg-slate-800/80 text-slate-300">
                    <CameraOff className="h-6 w-6" />
                  </div>
                  <h3 className="text-base font-semibold text-slate-100">
                    {hasStartedOnce
                      ? "Camera Preview Stopped"
                      : "Camera Preview Ready to Start"}
                  </h3>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-slate-400">
                    {errorMessage
                      ? errorMessage
                      : hasStartedOnce
                        ? "All browser camera tracks and local bridge streams have been closed."
                        : "Press Start Camera to preview locally, or enter the local bridge token and press Start Monitoring to feed Module 6."}
                  </p>
                </>
              )}
            </div>
          )}
        </div>

        {/* Camera Controls vs Separate AI Monitoring Bridge Controls */}
        <div className="mt-4 space-y-3 border-t border-slate-800/80 pt-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onStartCamera}
                disabled={status === "CONNECTING" || hasActiveStream}
                className="inline-flex items-center gap-2 rounded-lg border border-blue-500/50 bg-blue-600/90 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Video className="h-3.5 w-3.5" />
                <span>
                  {status === "CONNECTING" ? "Requesting..." : "Start Camera"}
                </span>
              </button>

              <button
                type="button"
                onClick={onStopCamera}
                disabled={!hasActiveStream && status !== "CONNECTING"}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900/90 px-3.5 py-2 text-xs font-semibold text-slate-200 transition hover:border-rose-500/50 hover:text-rose-200 disabled:cursor-not-allowed disabled:opacity-45"
              >
                <VideoOff className="h-3.5 w-3.5" />
                <span>Stop Camera</span>
              </button>
            </div>

            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <Lock className="h-3.5 w-3.5 text-cyan-400" />
              <span>Localhost-only · Never sent to Module 9 or disk</span>
            </div>
          </div>

          {/* Separate Local Bridge AI Monitoring Controls */}
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-1 items-center gap-2">
                <KeyRound className="h-4 w-4 shrink-0 text-cyan-400" />
                <input
                  type="password"
                  value={pairingToken}
                  onChange={(e) => setPairingToken(e.target.value)}
                  placeholder="Enter local bridge pairing token (python -m src.local_bridge)"
                  autoComplete="off"
                  disabled={bridgeState === "CONNECTED" || bridgeState === "CONNECTING"}
                  className="w-full rounded-md border border-slate-700 bg-slate-950/90 px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none disabled:opacity-50"
                />
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <button
                  type="button"
                  onClick={() => onStartMonitoring(pairingToken)}
                  disabled={
                    bridgeState === "CONNECTED" || bridgeState === "CONNECTING"
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/45 bg-emerald-600/85 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>Start Monitoring</span>
                </button>

                <button
                  type="button"
                  onClick={onStopMonitoring}
                  disabled={
                    bridgeState !== "CONNECTED" && bridgeState !== "CONNECTING"
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-amber-500/50 hover:text-amber-200 disabled:cursor-not-allowed disabled:opacity-45"
                >
                  <Square className="h-3.5 w-3.5" />
                  <span>Stop Monitoring</span>
                </button>
              </div>
            </div>

            {bridgeError && (
              <p className="mt-2 text-xs text-rose-300">{bridgeError}</p>
            )}

            {bridgeState === "CONNECTED" && bridgeStatus && (
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
                <span className="inline-flex items-center gap-1.5 text-emerald-300">
                  <Activity className="h-3.5 w-3.5" />
                  Loopback stream paired (127.0.0.1:8765)
                </span>
                <span>
                  Frames: {bridgeStatus.camera_frames_processed ?? 0} processed ·{" "}
                  {bridgeStatus.dropped_frames ?? 0} dropped ·{" "}
                  {bridgeStatus.camera_measured_fps ?? 0} FPS
                </span>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
