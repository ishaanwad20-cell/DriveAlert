import { useCallback, useEffect, useRef, useState } from "react";

import {
  createLocalCameraController,
  type CameraSnapshotState
} from "../utils/cameraController";

export function useLocalCameraPreview() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const controllerRef = useRef<ReturnType<
    typeof createLocalCameraController
  > | null>(null);

  const [snapshot, setSnapshot] = useState<CameraSnapshotState>({
    status: "STOPPED",
    hasStartedOnce: false,
    stream: null,
    errorMessage: null,
    lastUpdatedIso: null
  });

  if (!controllerRef.current) {
    const mediaDevices =
      typeof navigator !== "undefined" ? navigator.mediaDevices : null;
    controllerRef.current = createLocalCameraController({
      mediaDevices,
      onChange: (next) => {
        setSnapshot(next);
      }
    });
  }

  // Bind or clear <video>.srcObject whenever stream changes
  useEffect(() => {
    const videoEl = videoRef.current;
    if (!videoEl) {
      return;
    }
    if (snapshot.stream) {
      videoEl.srcObject = snapshot.stream as unknown as MediaStream;
      void videoEl.play?.().catch(() => {
        // Ignore browser autoplay rejection if element is transitioning
      });
    } else {
      videoEl.srcObject = null;
    }
  }, [snapshot.stream]);

  // Release camera tracks automatically if tab becomes hidden or component unmounts
  useEffect(() => {
    const handleVisibility = () => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState === "hidden" &&
        controllerRef.current?.getState().stream !== null
      ) {
        controllerRef.current?.stopCamera(
          "Local camera preview stopped automatically when browser tab was hidden."
        );
      }
    };

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibility);
    }

    return () => {
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibility);
      }
      controllerRef.current?.dispose();
    };
  }, []);

  const startCamera = useCallback(async () => {
    await controllerRef.current?.startCamera();
  }, []);

  const stopCamera = useCallback(() => {
    controllerRef.current?.stopCamera();
  }, []);

  return {
    videoRef,
    status: snapshot.status,
    hasStartedOnce: snapshot.hasStartedOnce,
    hasActiveStream: snapshot.stream !== null,
    errorMessage: snapshot.errorMessage,
    startCamera,
    stopCamera
  };
}
