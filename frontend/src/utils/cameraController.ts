/**
 * Browser-local WebRTC camera preview lifecycle controller.
 *
 * Designed with explicit dependency injection so browser media acquisition,
 * permission denials, missing devices, track stop/unmount cleanup, and
 * duplicate-stream prevention can all be unit-tested deterministically.
 */

export type CameraPreviewStatus =
  | "STOPPED"
  | "CONNECTING"
  | "CONNECTED"
  | "PERMISSION_DENIED"
  | "UNAVAILABLE"
  | "DISCONNECTED";

export interface MinimalMediaTrack {
  stop: () => void;
  addEventListener?: (type: string, listener: () => void) => void;
  removeEventListener?: (type: string, listener: () => void) => void;
}

export interface MinimalMediaStream {
  getTracks: () => MinimalMediaTrack[];
}

export interface MediaDevicesLike {
  getUserMedia: (constraints: {
    video: { facingMode?: string };
    audio: boolean;
  }) => Promise<MinimalMediaStream>;
}

export interface CameraSnapshotState {
  status: CameraPreviewStatus;
  hasStartedOnce: boolean;
  stream: MinimalMediaStream | null;
  errorMessage: string | null;
  lastUpdatedIso: string | null;
}

function classifyMediaError(error: unknown): {
  status: CameraPreviewStatus;
  message: string;
} {
  const errName =
    typeof error === "object" && error !== null && "name" in error
      ? String((error as { name?: unknown }).name)
      : "";
  const rawMsg =
    error instanceof Error
      ? error.message
      : typeof error === "string"
        ? error
        : "Unknown camera error";

  if (
    errName === "NotAllowedError" ||
    errName === "PermissionDeniedError" ||
    errName === "SecurityError"
  ) {
    return {
      status: "PERMISSION_DENIED",
      message:
        "Camera permission was denied. Allow browser camera access and press Start Camera again to retry."
    };
  }

  if (
    errName === "NotFoundError" ||
    errName === "DevicesNotFoundError" ||
    errName === "OverconstrainedError"
  ) {
    return {
      status: "UNAVAILABLE",
      message:
        "No compatible front-facing camera was found on this device."
    };
  }

  if (errName === "NotReadableError" || errName === "TrackStartError") {
    return {
      status: "UNAVAILABLE",
      message:
        "Camera hardware is currently busy or unreadable by another application."
    };
  }

  return {
    status: "UNAVAILABLE",
    message: `Unable to start local camera preview: ${rawMsg}`
  };
}

export function createLocalCameraController(options: {
  mediaDevices?: MediaDevicesLike | null;
  onChange: (snapshot: CameraSnapshotState) => void;
}) {
  let state: CameraSnapshotState = {
    status: "STOPPED",
    hasStartedOnce: false,
    stream: null,
    errorMessage: null,
    lastUpdatedIso: null
  };

  let activeRequestToken = 0;
  let disposed = false;
  const trackCleanupFns: Array<() => void> = [];

  const emit = (next: Partial<CameraSnapshotState>) => {
    state = {
      ...state,
      ...next,
      lastUpdatedIso: new Date().toISOString()
    };
    options.onChange(state);
  };

  const stopTracks = (stream: MinimalMediaStream | null) => {
    while (trackCleanupFns.length > 0) {
      const cleanup = trackCleanupFns.pop();
      cleanup?.();
    }
    if (!stream) {
      return;
    }
    for (const track of stream.getTracks()) {
      try {
        track.stop();
      } catch {
        // Ignore already-stopped browser track errors cleanly
      }
    }
  };

  async function startCamera(): Promise<CameraSnapshotState> {
    if (disposed) {
      return state;
    }

    // Guard against duplicate streams when already connecting or connected
    if (state.status === "CONNECTING" || state.stream !== null) {
      return state;
    }

    const mediaDevices = options.mediaDevices;
    if (!mediaDevices || typeof mediaDevices.getUserMedia !== "function") {
      emit({
        status: "UNAVAILABLE",
        hasStartedOnce: true,
        stream: null,
        errorMessage:
          "Browser camera access (navigator.mediaDevices.getUserMedia) is unavailable in this context."
      });
      return state;
    }

    const requestToken = ++activeRequestToken;
    emit({
      status: "CONNECTING",
      hasStartedOnce: true,
      errorMessage: null
    });

    try {
      const stream = await mediaDevices.getUserMedia({
        video: { facingMode: "user" },
        audio: false
      });

      // Handle stop/unmount/superseding action while permission prompt was open
      if (disposed || requestToken !== activeRequestToken) {
        stopTracks(stream);
        return state;
      }

      const tracks = stream.getTracks();
      if (tracks.length === 0) {
        stopTracks(stream);
        emit({
          status: "UNAVAILABLE",
          stream: null,
          errorMessage: "Camera opened without any active video track."
        });
        return state;
      }

      for (const track of tracks) {
        const handleEnded = () => {
          if (disposed || state.stream !== stream) {
            return;
          }
          stopTracks(stream);
          emit({
            status: "DISCONNECTED",
            stream: null,
            errorMessage:
              "Camera disconnected unexpectedly. Reconnect your camera and press Start Camera."
          });
        };
        track.addEventListener?.("ended", handleEnded);
        trackCleanupFns.push(() => {
          track.removeEventListener?.("ended", handleEnded);
        });
      }

      emit({
        status: "CONNECTED",
        stream,
        errorMessage: null
      });
      return state;
    } catch (err) {
      if (disposed || requestToken !== activeRequestToken) {
        return state;
      }
      const classified = classifyMediaError(err);
      emit({
        status: classified.status,
        stream: null,
        errorMessage: classified.message
      });
      return state;
    }
  }

  function stopCamera(reasonMessage?: string): CameraSnapshotState {
    activeRequestToken += 1;
    stopTracks(state.stream);
    emit({
      status: "STOPPED",
      stream: null,
      errorMessage: reasonMessage ?? null
    });
    return state;
  }

  function dispose(): void {
    disposed = true;
    activeRequestToken += 1;
    stopTracks(state.stream);
    state = {
      ...state,
      status: "STOPPED",
      stream: null
    };
  }

  function getState(): CameraSnapshotState {
    return state;
  }

  return {
    startCamera,
    stopCamera,
    dispose,
    getState
  };
}
