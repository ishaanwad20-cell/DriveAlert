import { apiClient, buildManagerHeaders } from "./apiClient";
import type {
  AcknowledgementStatus,
  AlertActionPayload,
  AlertLevel,
  AlertResponse,
  PaginatedResponse
} from "../types/api";

export interface ListAlertsParams {
  acknowledgement_status?: AcknowledgementStatus;
  level?: AlertLevel;
  driver_id?: string;
  device_id?: string;
  session_id?: string;
  limit?: number;
  offset?: number;
}

export async function listAlerts(
  params: ListAlertsParams = {}
): Promise<PaginatedResponse<AlertResponse>> {
  const response = await apiClient.get<PaginatedResponse<AlertResponse>>(
    "/api/alerts",
    { params }
  );
  return response.data;
}

export async function getAlert(alertId: string): Promise<AlertResponse> {
  const response = await apiClient.get<AlertResponse>(
    `/api/alerts/${encodeURIComponent(alertId)}`
  );
  return response.data;
}

export async function acknowledgeAlert(
  alertId: string,
  payload: AlertActionPayload,
  managerToken?: string
): Promise<AlertResponse> {
  const response = await apiClient.post<AlertResponse>(
    `/api/alerts/${encodeURIComponent(alertId)}/acknowledge`,
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function resolveAlert(
  alertId: string,
  payload: AlertActionPayload,
  managerToken?: string
): Promise<AlertResponse> {
  const response = await apiClient.post<AlertResponse>(
    `/api/alerts/${encodeURIComponent(alertId)}/resolve`,
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}
