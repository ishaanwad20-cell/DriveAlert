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

export interface FleetWebSocketEnvelope<T = Record<string, unknown>> {
  event_type: FleetWebSocketEventType;
  timestamp: string;
  data: T;
}

export type DataSourceMode = "live" | "demo";

// ---------------------------------------------------------------------------
// Module 11: Shift Management, Driver Availability & Smart Dispatch Types
// ---------------------------------------------------------------------------

export type EmploymentStatus = "ACTIVE" | "ON_LEAVE" | "SUSPENDED" | "INACTIVE";
export type ScheduledShiftStatus =
  | "SCHEDULED"
  | "ACTIVE"
  | "COMPLETED"
  | "CANCELLED";
export type ShiftAssignmentStatus =
  | "ASSIGNED"
  | "CHECKED_IN"
  | "CHECKED_OUT"
  | "UNASSIGNED"
  | "NO_SHOW";
export type DispatchPriority = "LOW" | "NORMAL" | "HIGH" | "URGENT";
export type DispatchRequestStatus =
  | "OPEN"
  | "ASSIGNED"
  | "CANCELLED"
  | "COMPLETED";
export type DispatchDecisionType = "CONFIRMED" | "OVERRIDDEN" | "CANCELLED";

export interface BreakWindowPayload {
  break_id?: string | null;
  label: string;
  start_time: string;
  end_time: string;
}

export interface BreakWindowRecord {
  break_id: string;
  label: string;
  start_time: string;
  end_time: string;
}

export interface ShiftAssignmentResponse {
  assignment_id: string;
  shift_id: string;
  driver_id: string;
  driver_name: string | null;
  employee_code: string | null;
  assignment_status: ShiftAssignmentStatus | string;
  assigned_at: string;
  checked_in_at: string | null;
  checked_out_at: string | null;
  missed_check_in: boolean;
  assigned_by: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ShiftResponse {
  shift_id: string;
  shift_name: string;
  start_time: string;
  end_time: string;
  status: ScheduledShiftStatus | string;
  required_drivers: number;
  assigned_count: number;
  checked_in_count: number;
  missed_check_in_count: number;
  coverage_pct: number;
  vehicle_id: string | null;
  required_qualification: string | null;
  break_schedule: BreakWindowRecord[];
  notes: string | null;
  assignments: ShiftAssignmentResponse[];
  created_at: string;
  updated_at: string;
}

export interface ShiftCreatePayload {
  shift_id?: string | null;
  shift_name: string;
  start_time: string;
  end_time: string;
  required_drivers?: number;
  vehicle_id?: string | null;
  required_qualification?: string | null;
  break_schedule?: BreakWindowPayload[];
  driver_ids?: string[];
  status?: ScheduledShiftStatus;
  notes?: string | null;
}

export interface ShiftUpdatePayload {
  shift_name?: string;
  start_time?: string;
  end_time?: string;
  required_drivers?: number;
  vehicle_id?: string | null;
  required_qualification?: string | null;
  break_schedule?: BreakWindowPayload[];
  status?: ScheduledShiftStatus;
  notes?: string | null;
}

export interface ShiftAnalyticsSummary {
  scheduled_count: number;
  active_count: number;
  completed_count: number;
  cancelled_count: number;
  total_assigned_slots: number;
  total_required_slots: number;
  coverage_pct: number;
  checked_in_active_count: number;
  missed_check_in_count: number;
  utilization_pct: number;
  drivers_on_break_count: number;
  timestamp: string;
}

export interface DriverAvailabilityResponse {
  driver_id: string;
  full_name: string;
  employee_code: string;
  employment_status: EmploymentStatus | string;
  duty_status: ShiftStatus | string;
  shift_status_detail: string;
  device_status: string;
  monitoring_status: string;
  safety_review_status: string;
  available_for_dispatch: boolean;
  requires_safety_review: boolean;
  assigned_device_id: string | null;
  active_session_id: string | null;
  active_shift_id: string | null;
  active_shift_name: string | null;
  on_scheduled_break: boolean;
  last_shift_ended_at: string | null;
  rest_minutes_since_last_shift: number | null;
  rest_compliant: boolean;
  unresolved_alert_count: number;
  unresolved_high_priority_alerts: number;
  latest_monitoring_timestamp: string | null;
  monitoring_fresh: boolean;
  qualifications: string[];
  notes: string[];
  policy_label: string;
}

export interface DispatchPolicyResponse {
  policy_label: string;
  min_rest_between_shifts_minutes: number;
  max_shift_duration_minutes: number;
  check_in_grace_minutes: number;
  block_on_insufficient_rest: boolean;
  monitoring_freshness_window_sec: number;
  device_disconnected_penalizes_only_readiness: boolean;
  require_manager_safety_review_ack: boolean;
  scoring_weights: Record<string, number>;
}

export interface DispatchRequestCreatePayload {
  request_id?: string | null;
  title: string;
  route_description?: string;
  vehicle_id?: string | null;
  required_qualification?: string | null;
  scheduled_start: string;
  scheduled_end: string;
  priority?: DispatchPriority;
  created_by?: string;
  idempotency_key?: string | null;
  notes?: string | null;
}

export interface DispatchRequestResponse {
  request_id: string;
  title: string;
  route_description: string;
  vehicle_id: string | null;
  required_qualification: string | null;
  scheduled_start: string;
  scheduled_end: string;
  priority: DispatchPriority | string;
  status: DispatchRequestStatus | string;
  assigned_driver_id: string | null;
  assigned_at: string | null;
  created_by: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface DispatchFactorScore {
  factor_name: string;
  weight: number;
  raw_score_0_to_1: number;
  weighted_points: number;
  rationale: string;
}

export interface DispatchCandidateRecommendation {
  driver_id: string;
  full_name: string;
  employee_code: string;
  eligible: boolean;
  rank: number | null;
  total_score: number;
  recommended: boolean;
  requires_safety_review: boolean;
  exclusion_reasons: string[];
  attention_flags: string[];
  explanation_summary: string;
  factor_scores: DispatchFactorScore[];
  availability: DriverAvailabilityResponse;
}

export interface DispatchRecommendationResponse {
  request: DispatchRequestResponse;
  policy: DispatchPolicyResponse;
  generated_at: string;
  eligible_count: number;
  excluded_count: number;
  candidates: DispatchCandidateRecommendation[];
}

export interface DispatchConfirmPayload {
  driver_id: string;
  actor_id: string;
  override?: boolean;
  override_reason?: string | null;
  safety_review_acknowledged?: boolean;
  idempotency_key?: string | null;
}

export interface DispatchAssignmentResponse {
  dispatch_assignment_id: string;
  request_id: string;
  driver_id: string;
  driver_name: string | null;
  request_title: string | null;
  decision_type: DispatchDecisionType | string;
  status: string;
  recommended_rank: number | null;
  recommendation_score: number | null;
  was_top_recommendation: boolean;
  override_reason: string | null;
  safety_review_acknowledged: boolean;
  explanation_summary: string;
  factor_breakdown: Record<string, unknown>;
  decided_by: string;
  decided_at: string;
  created_at: string;
}

export interface DispatchAnalyticsSummary {
  open_requests_count: number;
  assigned_requests_count: number;
  completed_requests_count: number;
  total_confirmations: number;
  override_count: number;
  override_rate_pct: number;
  available_drivers_count: number;
  pending_safety_reviews_count: number;
  timestamp: string;
}
