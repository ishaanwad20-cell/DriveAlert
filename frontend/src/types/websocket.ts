import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "./api.ts";

export type FleetWebSocketConnectionState =
  | "CONNECTING"
  | "CONNECTED"
  | "RECONNECTING"
  | "DISCONNECTED"
  | "ERROR";

export type KnownServerWebSocketEventType =
  | "device_connected"
  | "device_disconnected"
  | "driver_status_updated"
  | "monitoring_event"
  | "fatigue_alert_created"
  | "alert_acknowledged"
  | "alert_resolved"
  | "session_started"
  | "session_ended"
  | "heartbeat"
  | "pong";

export interface MonitoringEventWsPayload extends MonitoringEventResponse {
  alert_id?: string;
}

export interface DriverStatusWsPayload extends DriverResponse {
  assigned_device_id?: string;
}

export type ParsedFleetWebSocketMessage =
  | {
      event_type: "device_connected" | "device_disconnected";
      timestamp: string;
      data: DeviceResponse;
    }
  | {
      event_type: "driver_status_updated";
      timestamp: string;
      data: DriverStatusWsPayload;
    }
  | {
      event_type: "session_started" | "session_ended";
      timestamp: string;
      data: SessionResponse;
    }
  | {
      event_type: "monitoring_event";
      timestamp: string;
      data: MonitoringEventWsPayload;
    }
  | {
      event_type:
        | "fatigue_alert_created"
        | "alert_acknowledged"
        | "alert_resolved";
      timestamp: string;
      data: AlertResponse;
    }
  | {
      event_type: "heartbeat";
      timestamp: string;
      data: { connected_clients?: number };
    }
  | {
      event_type: "pong";
      timestamp: string;
      data: { client_id?: string };
    };

const KNOWN_EVENT_TYPES = new Set<KnownServerWebSocketEventType>([
  "device_connected",
  "device_disconnected",
  "driver_status_updated",
  "monitoring_event",
  "fatigue_alert_created",
  "alert_acknowledged",
  "alert_resolved",
  "session_started",
  "session_ended",
  "heartbeat",
  "pong"
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * Safely parse and validate an incoming raw WebSocket payload against Module 9's
 * `/ws/fleet` envelope (`{ event_type, timestamp, data }`).
 * Returns `null` for malformed JSON, invalid shapes, or unknown event types.
 */
export function parseFleetWebSocketMessage(
  rawData: unknown
): ParsedFleetWebSocketMessage | null {
  let parsed: unknown = rawData;
  if (typeof rawData === "string") {
    try {
      parsed = JSON.parse(rawData);
    } catch {
      return null;
    }
  }

  if (!isRecord(parsed)) {
    return null;
  }

  const eventType = parsed.event_type;
  const timestamp = parsed.timestamp;
  const data = parsed.data;

  if (
    typeof eventType !== "string" ||
    !KNOWN_EVENT_TYPES.has(eventType as KnownServerWebSocketEventType)
  ) {
    return null;
  }
  if (typeof timestamp !== "string" || !timestamp.trim()) {
    return null;
  }
  if (!isRecord(data)) {
    return null;
  }

  switch (eventType as KnownServerWebSocketEventType) {
    case "device_connected":
    case "device_disconnected":
      if (typeof data.device_id !== "string") return null;
      break;
    case "driver_status_updated":
      if (typeof data.driver_id !== "string") return null;
      break;
    case "session_started":
    case "session_ended":
      if (typeof data.session_id !== "string") return null;
      break;
    case "monitoring_event":
      if (
        typeof data.event_id !== "string" ||
        typeof data.session_id !== "string"
      ) {
        return null;
      }
      break;
    case "fatigue_alert_created":
    case "alert_acknowledged":
    case "alert_resolved":
      if (
        typeof data.alert_id !== "string" ||
        typeof data.event_id !== "string"
      ) {
        return null;
      }
      break;
    case "heartbeat":
    case "pong":
      break;
  }

  return parsed as unknown as ParsedFleetWebSocketMessage;
}
