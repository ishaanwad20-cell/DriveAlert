import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

import {
  LocalBridgeClient,
  type BridgePairingParams,
  type LocalBridgeConnectionState,
  type LocalBridgeDerivedStatus
} from "../services/localBridgeClient";

export function useLocalBridgeMonitoring(params: {
  videoRef: RefObject<HTMLVideoElement>;
  cameraHasActiveStream: boolean;
  startCamera: () => Promise<void>;
}) {
  const { videoRef, cameraHasActiveStream, startCamera } = params;

  const clientRef = useRef<LocalBridgeClient | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const captureTimerRef = useRef<number | null>(null);
  const encodingBusyRef = useRef<boolean>(false);
  const pairingParamsRef = useRef<BridgePairingParams>({
    bridge_session_id: "",
    max_width: 1280,
    max_height: 720,
    target_fps: 10,
    max_payload_bytes: 1_048_576
  });

  const [bridgeState, setBridgeState] =
    useState<LocalBridgeConnectionState>("NOT CONNECTED");
  const [bridgeStatus, setBridgeStatus] =
    useState<LocalBridgeDerivedStatus | null>(null);
  const [bridgeError, setBridgeError] = useState<string | null>(null);
  const [monitoringRequested, setMonitoringRequested] =
    useState<boolean>(false);

  if (!clientRef.current) {
    clientRef.current = new LocalBridgeClient();
  }

  const stopCaptureLoop = useCallback(() => {
    if (captureTimerRef.current !== null) {
      window.clearInterval(captureTimerRef.current);
      captureTimerRef.current = null;
    }
    encodingBusyRef.current = false;
  }, []);

  const stopMonitoring = useCallback(() => {
    setMonitoringRequested(false);
    stopCaptureLoop();
    clientRef.current?.disconnect();
    setBridgeStatus(null);
  }, [stopCaptureLoop]);

  const startCaptureLoop = useCallback(() => {
    stopCaptureLoop();
    const fps = Math.min(15, Math.max(1, pairingParamsRef.current.target_fps));
    const intervalMs = Math.round(1000 / fps);

    captureTimerRef.current = window.setInterval(() => {
      const video = videoRef.current;
      const client = clientRef.current;
      if (
        !video ||
        !client ||
        !client.isPaired() ||
        video.readyState < 2 ||
        video.videoWidth === 0 ||
        video.videoHeight === 0 ||
        encodingBusyRef.current
      ) {
        return;
      }

      const maxW = pairingParamsRef.current.max_width;
      const maxH = pairingParamsRef.current.max_height;
      const scale = Math.min(
        1,
        maxW / video.videoWidth,
        maxH / video.videoHeight
      );
      const targetW = Math.max(1, Math.round(video.videoWidth * scale));
      const targetH = Math.max(1, Math.round(video.videoHeight * scale));

      if (!canvasRef.current) {
        canvasRef.current = document.createElement("canvas");
      }
      const canvas = canvasRef.current;
      if (canvas.width !== targetW) canvas.width = targetW;
      if (canvas.height !== targetH) canvas.height = targetH;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      encodingBusyRef.current = true;
      ctx.drawImage(video, 0, 0, targetW, targetH);

      canvas.toBlob(
        (blob) => {
          if (!blob) {
            encodingBusyRef.current = false;
            return;
          }
          void blob
            .arrayBuffer()
            .then((buf) => {
              client.sendJpegFrame(
                new Uint8Array(buf),
                pairingParamsRef.current.max_payload_bytes
              );
            })
            .finally(() => {
              encodingBusyRef.current = false;
            });
        },
        "image/jpeg",
        0.78
      );
    }, intervalMs);
  }, [stopCaptureLoop, videoRef]);

  useEffect(() => {
    const client = clientRef.current;
    if (!client) return undefined;

    const unsubState = client.subscribeState((next) => {
      setBridgeState(next);
      if (next !== "CONNECTED") {
        stopCaptureLoop();
      }
    });
    const unsubStatus = client.subscribeStatus((status) => {
      setBridgeStatus(status);
    });
    const unsubErr = client.subscribeErrors((errMsg) => {
      setBridgeError(errMsg);
    });
    const unsubPaired = client.subscribePaired((pairedParams) => {
      pairingParamsRef.current = pairedParams;
      setBridgeError(null);
      startCaptureLoop();
    });

    return () => {
      unsubState();
      unsubStatus();
      unsubErr();
      unsubPaired();
      stopCaptureLoop();
      client.disconnect();
    };
  }, [startCaptureLoop, stopCaptureLoop]);

  // Stopping local camera preview MUST also stop monitoring & close local bridge
  useEffect(() => {
    if (!cameraHasActiveStream && monitoringRequested) {
      stopMonitoring();
    }
  }, [cameraHasActiveStream, monitoringRequested, stopMonitoring]);

  const startMonitoring = useCallback(
    async (pairingToken: string) => {
      setBridgeError(null);
      if (!cameraHasActiveStream) {
        await startCamera();
      }
      setMonitoringRequested(true);
      clientRef.current?.connect(pairingToken);
    },
    [cameraHasActiveStream, startCamera]
  );

  // If startCamera failed to produce an active stream, stop bridge attempt cleanly
  useEffect(() => {
    if (
      monitoringRequested &&
      bridgeState === "CONNECTED" &&
      !cameraHasActiveStream
    ) {
      stopMonitoring();
    }
  }, [monitoringRequested, bridgeState, cameraHasActiveStream, stopMonitoring]);

  return {
    bridgeState,
    bridgeStatus,
    bridgeError,
    monitoringRequested,
    startMonitoring,
    stopMonitoring
  };
}
