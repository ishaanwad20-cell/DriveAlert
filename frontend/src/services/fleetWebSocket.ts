import { WS_FLEET_URL } from "../config/env.ts";
import {
  parseFleetWebSocketMessage,
  type FleetWebSocketConnectionState,
  type ParsedFleetWebSocketMessage
} from "../types/websocket.ts";

export interface WebSocketLike {
  readonly readyState: number;
  send: (data: string) => void;
  close: (code?: number, reason?: string) => void;
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onerror: ((event: unknown) => void) | null;
  onclose: ((event: { code?: number; reason?: string }) => void) | null;
}

export type WebSocketFactory = (url: string) => WebSocketLike;

export interface FleetWebSocketClientOptions {
  url?: string;
  webSocketFactory?: WebSocketFactory;
  baseReconnectDelayMs?: number;
  maxReconnectDelayMs?: number;
  heartbeatPingIntervalMs?: number;
  randomFn?: () => number;
}

const WS_CONNECTING = 0;
const WS_OPEN = 1;

export function computeReconnectDelayMs(params: {
  attempt: number;
  baseDelayMs: number;
  maxDelayMs: number;
  randomFn?: () => number;
}): number {
  const { attempt, baseDelayMs, maxDelayMs, randomFn = Math.random } = params;
  const exp = Math.min(maxDelayMs, baseDelayMs * Math.pow(2, Math.max(0, attempt)));
  // ±25% jitter
  const jitterFactor = 0.75 + randomFn() * 0.5;
  return Math.max(Math.min(200, baseDelayMs), Math.round(exp * jitterFactor));
}

export class FleetWebSocketClient {
  private readonly url: string;
  private readonly webSocketFactory: WebSocketFactory;
  private readonly baseReconnectDelayMs: number;
  private readonly maxReconnectDelayMs: number;
  private readonly heartbeatPingIntervalMs: number;
  private readonly randomFn: () => number;

  private socket: WebSocketLike | null = null;
  private state: FleetWebSocketConnectionState = "DISCONNECTED";
  private intentionalClose = false;
  private reconnectAttempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;

  private readonly stateListeners = new Set<
    (state: FleetWebSocketConnectionState) => void
  >();
  private readonly messageListeners = new Set<
    (message: ParsedFleetWebSocketMessage) => void
  >();
  private readonly errorListeners = new Set<(reason: string) => void>();

  constructor(options: FleetWebSocketClientOptions = {}) {
    this.url = options.url ?? WS_FLEET_URL;
    this.webSocketFactory =
      options.webSocketFactory ??
      ((targetUrl: string) =>
        new WebSocket(targetUrl) as unknown as WebSocketLike);
    this.baseReconnectDelayMs = options.baseReconnectDelayMs ?? 1000;
    this.maxReconnectDelayMs = options.maxReconnectDelayMs ?? 30_000;
    this.heartbeatPingIntervalMs = options.heartbeatPingIntervalMs ?? 25_000;
    this.randomFn = options.randomFn ?? Math.random;
  }

  getState(): FleetWebSocketConnectionState {
    return this.state;
  }

  getReconnectAttempt(): number {
    return this.reconnectAttempt;
  }

  subscribeState(
    listener: (state: FleetWebSocketConnectionState) => void
  ): () => void {
    this.stateListeners.add(listener);
    listener(this.state);
    return () => {
      this.stateListeners.delete(listener);
    };
  }

  subscribeMessages(
    listener: (message: ParsedFleetWebSocketMessage) => void
  ): () => void {
    this.messageListeners.add(listener);
    return () => {
      this.messageListeners.delete(listener);
    };
  }

  subscribeErrors(listener: (reason: string) => void): () => void {
    this.errorListeners.add(listener);
    return () => {
      this.errorListeners.delete(listener);
    };
  }

  private setState(next: FleetWebSocketConnectionState): void {
    if (this.state === next) {
      return;
    }
    this.state = next;
    for (const listener of this.stateListeners) {
      listener(next);
    }
  }

  private emitError(reason: string): void {
    for (const listener of this.errorListeners) {
      listener(reason);
    }
  }

  private clearTimers(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.pingTimer !== null) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  connect(): void {
    // Prevent duplicate connections if already connecting or open
    if (
      this.socket &&
      (this.socket.readyState === WS_CONNECTING ||
        this.socket.readyState === WS_OPEN)
    ) {
      return;
    }

    this.intentionalClose = false;
    this.clearTimers();
    this.setState(this.reconnectAttempt > 0 ? "RECONNECTING" : "CONNECTING");

    let ws: WebSocketLike;
    try {
      ws = this.webSocketFactory(this.url);
    } catch (err) {
      this.setState("ERROR");
      this.emitError(
        err instanceof Error ? err.message : "Failed to initialize WebSocket"
      );
      this.scheduleReconnect();
      return;
    }

    this.socket = ws;

    ws.onopen = () => {
      if (this.socket !== ws || this.intentionalClose) {
        return;
      }
      this.reconnectAttempt = 0;
      this.setState("CONNECTED");
      this.startPingLoop(ws);
    };

    ws.onmessage = (event) => {
      if (this.socket !== ws) {
        return;
      }
      const parsed = parseFleetWebSocketMessage(event.data);
      if (!parsed) {
        return;
      }
      for (const listener of this.messageListeners) {
        listener(parsed);
      }
    };

    ws.onerror = () => {
      if (this.socket !== ws || this.intentionalClose) {
        return;
      }
      this.setState("ERROR");
      this.emitError("WebSocket transport error on /ws/fleet");
    };

    ws.onclose = () => {
      if (this.socket === ws) {
        this.socket = null;
      }
      this.clearTimers();

      if (this.intentionalClose) {
        this.setState("DISCONNECTED");
        return;
      }

      this.setState("RECONNECTING");
      this.scheduleReconnect();
    };
  }

  private startPingLoop(ws: WebSocketLike): void {
    if (this.heartbeatPingIntervalMs <= 0) {
      return;
    }
    this.pingTimer = setInterval(() => {
      if (this.socket === ws && ws.readyState === WS_OPEN) {
        try {
          ws.send("ping");
        } catch {
          // Close handler will manage reconnection if socket fails on send
        }
      }
    }, this.heartbeatPingIntervalMs);
  }

  private scheduleReconnect(): void {
    if (this.intentionalClose || this.reconnectTimer !== null) {
      return;
    }
    const delay = computeReconnectDelayMs({
      attempt: this.reconnectAttempt,
      baseDelayMs: this.baseReconnectDelayMs,
      maxDelayMs: this.maxReconnectDelayMs,
      randomFn: this.randomFn
    });
    this.reconnectAttempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.intentionalClose) {
        this.connect();
      }
    }, delay);
  }

  disconnect(): void {
    this.intentionalClose = true;
    this.reconnectAttempt = 0;
    this.clearTimers();

    const active = this.socket;
    this.socket = null;
    if (active) {
      active.onopen = null;
      active.onmessage = null;
      active.onerror = null;
      active.onclose = null;
      try {
        active.close(1000, "Client disconnected");
      } catch {
        // Ignore already-closed WebSocket errors cleanly
      }
    }
    this.setState("DISCONNECTED");
  }
}

export const sharedFleetWebSocket = new FleetWebSocketClient();
