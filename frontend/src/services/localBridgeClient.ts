import { isLoopbackWebSocketUrl, LOCAL_BRIDGE_WS_URL } from "../config/env.ts";

export type LocalBridgeConnectionState =
  | "NOT CONNECTED"
  | "CONNECTING"
  | "CONNECTED"
  | "ERROR";

export interface LocalBridgeDerivedStatus {
  bridge_connected: boolean;
  driver_id?: string | null;
  device_id?: string | null;
  session_id?: string | null;
  vision_pipeline_status?: string;
  camera_worker_connected?: boolean;
  camera_health?: string;
  camera_frames_processed?: number;
  camera_measured_fps?: number;
  warmup_remaining_sec?: number | null;
  face_detected?: boolean | null;
  face_present_pct?: number | null;
  ecg_connected?: boolean;
  ecg_health?: string;
  multimodal_active?: boolean;
  decision_state?: string | null;
  alert_level?: string | null;
  accepted_frames?: number;
  dropped_frames?: number;
  arrival_fps?: number;
  derived_metrics?: {
    ear?: number | null;
    mar?: number | null;
    perclos_pct?: number;
    blink_rate_bpm?: number;
    pose_valid?: boolean;
  } | null;
}

export interface BridgePairingParams {
  max_width: number;
  max_height: number;
  target_fps: number;
  max_payload_bytes: number;
  bridge_session_id: string;
}

export interface BridgeWebSocketLike {
  readonly readyState: number;
  readonly bufferedAmount?: number;
  send: (data: string | Uint8Array | ArrayBuffer) => void;
  close: (code?: number, reason?: string) => void;
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onerror: ((event: unknown) => void) | null;
  onclose: ((event: { code?: number; reason?: string }) => void) | null;
}

const FRAME_PACKET_MAGIC = [0x44, 0x41, 0x46, 0x4d]; // "DAFM"
const FRAME_HEADER_SIZE = 16;

/**
 * Encode a 16-byte big-endian binary header + JPEG payload matching
 * `src/local_bridge/protocol.py` (`>4sId`).
 */
export function encodeBinaryCameraPacket(
  seq: number,
  clientTsMs: number,
  jpegBytes: Uint8Array
): Uint8Array {
  const out = new Uint8Array(FRAME_HEADER_SIZE + jpegBytes.byteLength);
  out.set(FRAME_PACKET_MAGIC, 0);
  const view = new DataView(out.buffer);
  view.setUint32(4, seq >>> 0, false);
  view.setFloat64(8, clientTsMs, false);
  out.set(jpegBytes, FRAME_HEADER_SIZE);
  return out;
}

export class LocalBridgeClient {
  private readonly url: string;
  private readonly socketFactory: (url: string) => BridgeWebSocketLike;
  private socket: BridgeWebSocketLike | null = null;
  private state: LocalBridgeConnectionState = "NOT CONNECTED";
  private intentionalClose = false;
  private paired = false;
  private seqCounter = 0;

  private readonly stateListeners = new Set<
    (state: LocalBridgeConnectionState) => void
  >();
  private readonly statusListeners = new Set<
    (status: LocalBridgeDerivedStatus) => void
  >();
  private readonly errorListeners = new Set<(message: string) => void>();
  private readonly pairedListeners = new Set<
    (params: BridgePairingParams) => void
  >();

  constructor(options?: {
    url?: string;
    socketFactory?: (url: string) => BridgeWebSocketLike;
  }) {
    const candidateUrl = options?.url ?? LOCAL_BRIDGE_WS_URL;
    if (!isLoopbackWebSocketUrl(candidateUrl)) {
      throw new Error(
        "Local camera bridge URL must target a loopback interface (127.0.0.1 / localhost)"
      );
    }
    this.url = candidateUrl;
    this.socketFactory =
      options?.socketFactory ??
      ((target) => new WebSocket(target) as unknown as BridgeWebSocketLike);
  }

  getState(): LocalBridgeConnectionState {
    return this.state;
  }

  isPaired(): boolean {
    return this.paired;
  }

  subscribeState(
    listener: (state: LocalBridgeConnectionState) => void
  ): () => void {
    this.stateListeners.add(listener);
    listener(this.state);
    return () => {
      this.stateListeners.delete(listener);
    };
  }

  subscribeStatus(
    listener: (status: LocalBridgeDerivedStatus) => void
  ): () => void {
    this.statusListeners.add(listener);
    return () => {
      this.statusListeners.delete(listener);
    };
  }

  subscribeErrors(listener: (message: string) => void): () => void {
    this.errorListeners.add(listener);
    return () => {
      this.errorListeners.delete(listener);
    };
  }

  subscribePaired(listener: (params: BridgePairingParams) => void): () => void {
    this.pairedListeners.add(listener);
    return () => {
      this.pairedListeners.delete(listener);
    };
  }

  private setState(next: LocalBridgeConnectionState): void {
    if (this.state === next) return;
    this.state = next;
    for (const cb of this.stateListeners) cb(next);
  }

  private emitError(msg: string): void {
    for (const cb of this.errorListeners) cb(msg);
  }

  connect(pairingToken: string): void {
    const trimmed = pairingToken.trim();
    if (!trimmed) {
      this.setState("ERROR");
      this.emitError("Local pairing token is required to start monitoring.");
      return;
    }

    if (
      this.socket &&
      (this.socket.readyState === 0 || this.socket.readyState === 1)
    ) {
      return;
    }

    this.intentionalClose = false;
    this.paired = false;
    this.seqCounter = 0;
    this.setState("CONNECTING");

    let ws: BridgeWebSocketLike;
    try {
      ws = this.socketFactory(this.url);
    } catch (err) {
      this.setState("ERROR");
      this.emitError(
        err instanceof Error ? err.message : "Failed to open local bridge socket"
      );
      return;
    }

    this.socket = ws;

    ws.onopen = () => {
      if (this.socket !== ws || this.intentionalClose) return;
      // Send pairing secret strictly in WebSocket control payload (never in URL query string)
      ws.send(JSON.stringify({ type: "pair", token: trimmed }));
    };

    ws.onmessage = (event) => {
      if (this.socket !== ws || typeof event.data !== "string") return;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(event.data) as Record<string, unknown>;
      } catch {
        return;
      }

      if (parsed.type === "paired") {
        this.paired = true;
        this.setState("CONNECTED");
        const params: BridgePairingParams = {
          bridge_session_id: String(parsed.bridge_session_id ?? ""),
          max_width: Number(parsed.max_width ?? 1280),
          max_height: Number(parsed.max_height ?? 720),
          target_fps: Number(parsed.target_fps ?? 10),
          max_payload_bytes: Number(parsed.max_payload_bytes ?? 1_048_576)
        };
        for (const cb of this.pairedListeners) cb(params);
      } else if (parsed.type === "status") {
        const status = parsed as unknown as LocalBridgeDerivedStatus;
        for (const cb of this.statusListeners) cb(status);
      } else if (parsed.type === "error") {
        this.paired = false;
        this.setState("ERROR");
        this.emitError(
          typeof parsed.message === "string"
            ? parsed.message
            : "Local bridge rejected connection"
        );
      }
    };

    ws.onerror = () => {
      if (this.socket !== ws || this.intentionalClose) return;
      this.paired = false;
      this.setState("ERROR");
      this.emitError(
        "Unable to reach local Python bridge on 127.0.0.1:8765. Ensure `python -m src.local_bridge` is running."
      );
    };

    ws.onclose = (ev) => {
      if (this.socket === ws) {
        this.socket = null;
      }
      this.paired = false;
      if (this.intentionalClose) {
        this.setState("NOT CONNECTED");
      } else if (this.state !== "ERROR") {
        this.setState("NOT CONNECTED");
        if (ev.reason) {
          this.emitError(`Local bridge closed: ${ev.reason}`);
        }
      }
    };
  }

  sendJpegFrame(jpegBytes: Uint8Array, maxPayloadBytes = 1_048_576): boolean {
    const ws = this.socket;
    if (!ws || ws.readyState !== 1 || !this.paired) {
      return false;
    }
    if (jpegBytes.byteLength === 0 || jpegBytes.byteLength > maxPayloadBytes) {
      return false;
    }
    // Backpressure guard: drop frame locally if WebSocket send buffer backs up
    if (
      typeof ws.bufferedAmount === "number" &&
      ws.bufferedAmount > maxPayloadBytes * 2
    ) {
      return false;
    }

    this.seqCounter += 1;
    const packet = encodeBinaryCameraPacket(
      this.seqCounter,
      performance.now(),
      jpegBytes
    );
    ws.send(packet);
    return true;
  }

  disconnect(): void {
    this.intentionalClose = true;
    this.paired = false;
    const active = this.socket;
    this.socket = null;
    if (active) {
      try {
        if (active.readyState === 1) {
          active.send(JSON.stringify({ type: "stop" }));
        }
      } catch {
        // Ignore send errors while closing
      }
      active.onopen = null;
      active.onmessage = null;
      active.onerror = null;
      active.onclose = null;
      try {
        active.close(1000, "Monitoring stopped");
      } catch {
        // Ignore already-closed socket errors
      }
    }
    this.setState("NOT CONNECTED");
  }
}
