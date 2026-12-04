/**
 * TypeScript contracts matching DriveAlert Module 9 Pydantic schemas (`src/backend/schemas.py`).
 */

export type ShiftStatus = "OFF_DUTY" | "ON_DUTY" | "DRIVING" | "BREAK";

export type DeviceType = "SIMULATED" | "DESKTOP_PROTOTYPE" | "ESP32";

export type ConnectionStatus =
  | "CONNECTED"
  | "DISCONNECTED"
  | "RECONNECTING"
  | "ERROR";

export type SessionStatus = "ACTIVE" | "ENDED" | "INTERRUPTED";

export type AlertLevel = "INFO" | "WARNING" | "HIGH_PRIORITY" | "SYSTEM";

export type AcknowledgementStatus =
  | "UNACKNOWLEDGED"
  | "ACKNOWLEDGED"
  | "RESOLVED";

export interface HealthResponse {
  status: string;
  database_status: string;
  websocket_clients: number;
  timestamp: string;
}

export interface DriverResponse {
  driver_id: string;
  full_name: string;
  employee_code: string;
  phone: string | null;
  vehicle_id: string | null;
  shift_status: ShiftStatus | string;
  current_monitoring_state: string;
  created_at: string;
  updated_at: string;
}

export interface DriverCreatePayload {
  driver_id?: string | null;
  full_name: string;
  employee_code: string;
  phone?: string | null;
  vehicle_id?: string | null;
  shift_status?: ShiftStatus;
  current_monitoring_state?: string;
}

export interface DriverUpdatePayload {
  full_name?: string;
  phone?: string | null;
  vehicle_id?: string | null;
  shift_status?: ShiftStatus;
  current_monitoring_state?: string;
}

export interface DeviceResponse {
  device_id: string;
  device_type: DeviceType | string;
  firmware_version: string;
  transport: string;
  assigned_driver_id: string | null;
  connection_status: ConnectionStatus | string;
  is_simulated: boolean;
  lead_off_active: boolean;
  battery_percent: number | null;
  battery_voltage: number | null;
  last_seen: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface DeviceRegisterPayload {
  device_id: string;
  device_type?: DeviceType;
  firmware_version?: string;
  transport?: string;
  assigned_driver_id?: string | null;
  connection_status?: ConnectionStatus;
  is_simulated?: boolean;
  lead_off_active?: boolean;
  battery_percent?: number | null;
  battery_voltage?: number | null;
  metadata_json?: Record<string, unknown>;
}

export interface DeviceHeartbeatPayload {
  connection_status?: ConnectionStatus;
  lead_off_active?: boolean | null;
  battery_percent?: number | null;
  battery_voltage?: number | null;
  transport?: string | null;
  is_simulated?: boolean | null;
  last_seen?: string | null;
  metadata_json?: Record<string, unknown> | null;
}

export interface DeviceAssignPayload {
  driver_id: string | null;
}

export interface SessionResponse {
  session_id: string;
  driver_id: string | null;
  device_id: string | null;
  status: SessionStatus | string;
  started_at: string;
  ended_at: string | null;
  summary_notes: string | null;
  metadata_json: Record<string, unknown>;
}

export interface SessionStartPayload {
  session_id?: string | null;
  driver_id?: string | null;
  device_id?: string | null;
  started_at?: string | null;
  metadata_json?: Record<string, unknown>;
}

export interface SessionEndPayload {
  status?: SessionStatus;
  ended_at?: string | null;
  summary_notes?: string | null;
}

export interface MonitoringEventResponse {
  id: number;
  event_id: string;
  session_id: string;
  driver_id: string | null;
  device_id: string | null;
  timestamp: string;
  received_at: string;
  window_id: string | null;
  window_index: number | null;
  decision_state: string;
  alert_level: AlertLevel | string;
  explanation: string;
  contributing_modalities: string[];
  signal_quality: Record<string, unknown>;
  model_outputs: Record<string, unknown>;
  acknowledgement_status: AcknowledgementStatus | string;
}

export interface AlertResponse {
  alert_id: string;
  event_id: string;
  session_id: string;
  driver_id: string | null;
  device_id: string | null;
  level: AlertLevel | string;
  decision_state: string;
  reason: string;
  acknowledgement_status: AcknowledgementStatus | string;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  resolution_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface AlertActionPayload {
  actor_id: string;
  notes?: string | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export type FleetWebSocketEventType =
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

export interface FleetWebSocketEnvelope<T = Record<string, unknown>> {
  event_type: FleetWebSocketEventType;
  timestamp: string;
  data: T;
}

export type DataSourceMode = "live" | "demo";
