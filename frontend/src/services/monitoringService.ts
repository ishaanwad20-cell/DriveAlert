import { apiClient } from "./apiClient";
import type {
  AlertLevel,
  HealthResponse,
  MonitoringEventResponse,
  PaginatedResponse
} from "../types/api";

export interface ListMonitoringEventsParams {
  driver_id?: string;
  device_id?: string;
  session_id?: string;
  alert_level?: AlertLevel;
  decision_state?: string;
  since?: string;
  until?: string;
  limit?: number;
  offset?: number;
}

export async function fetchBackendHealth(): Promise<HealthResponse> {
  const response = await apiClient.get<HealthResponse>("/api/health");
  return response.data;
}

export async function listMonitoringEvents(
  params: ListMonitoringEventsParams = {}
): Promise<PaginatedResponse<MonitoringEventResponse>> {
  const response = await apiClient.get<
    PaginatedResponse<MonitoringEventResponse>
  >("/api/monitoring/events", { params });
  return response.data;
}

export async function getMonitoringEvent(
  eventId: string
): Promise<MonitoringEventResponse> {
  const response = await apiClient.get<MonitoringEventResponse>(
    `/api/monitoring/events/${encodeURIComponent(eventId)}`
  );
  return response.data;
}
