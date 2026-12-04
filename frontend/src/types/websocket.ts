import type {
  AlertResponse,
  DeviceResponse,
  DispatchAssignmentResponse,
  DispatchRequestResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse,
  ShiftResponse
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
  | "shift_created"
  | "shift_updated"
  | "shift_started"
  | "shift_completed"
  | "driver_checked_in"
  | "driver_checked_out"
  | "driver_assignment_changed"
  | "dispatch_request_created"
  | "dispatch_recommendation_generated"
  | "dispatch_assignment_confirmed"
  | "dispatch_assignment_overridden"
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
      event_type:
        | "shift_created"
        | "shift_updated"
        | "shift_started"
        | "shift_completed";
      timestamp: string;
      data: ShiftResponse;
    }
  | {
      event_type: "driver_checked_in" | "driver_checked_out";
      timestamp: string;
      data: {
        shift_id: string;
        driver_id: string;
        checked_in_at?: string;
        checked_out_at?: string;
        shift?: ShiftResponse;
      };
    }
  | {
      event_type: "driver_assignment_changed";
      timestamp: string;
      data: {
        action: string;
        shift_id: string;
        driver_id: string;
        assignment_id: string;
        shift?: ShiftResponse;
      };
    }
  | {
      event_type: "dispatch_request_created";
      timestamp: string;
      data: DispatchRequestResponse;
    }
  | {
      event_type: "dispatch_recommendation_generated";
      timestamp: string;
      data: {
        request_id: string;
        eligible_count: number;
        excluded_count: number;
        top_driver_id: string | null;
        generated_at: string;
      };
    }
  | {
      event_type:
        | "dispatch_assignment_confirmed"
        | "dispatch_assignment_overridden";
      timestamp: string;
      data: DispatchAssignmentResponse;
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
  "shift_created",
  "shift_updated",
  "shift_started",
  "shift_completed",
  "driver_checked_in",
  "driver_checked_out",
  "driver_assignment_changed",
  "dispatch_request_created",
  "dispatch_recommendation_generated",
  "dispatch_assignment_confirmed",
  "dispatch_assignment_overridden",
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
    case "shift_created":
    case "shift_updated":
    case "shift_started":
    case "shift_completed":
      if (typeof data.shift_id !== "string") return null;
      break;
    case "driver_checked_in":
    case "driver_checked_out":
    case "driver_assignment_changed":
      if (
        typeof data.shift_id !== "string" ||
        typeof data.driver_id !== "string"
      ) {
        return null;
      }
      break;
    case "dispatch_request_created":
    case "dispatch_recommendation_generated":
      if (typeof data.request_id !== "string") return null;
      break;
    case "dispatch_assignment_confirmed":
    case "dispatch_assignment_overridden":
      if (
        typeof data.dispatch_assignment_id !== "string" ||
        typeof data.request_id !== "string"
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
