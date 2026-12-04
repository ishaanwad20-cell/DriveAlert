import { apiClient, buildManagerHeaders } from "./apiClient";
import type {
  PaginatedResponse,
  ScheduledShiftStatus,
  ShiftAnalyticsSummary,
  ShiftCreatePayload,
  ShiftResponse,
  ShiftUpdatePayload
} from "../types/api";

export interface ListShiftsParams {
  status?: ScheduledShiftStatus;
  driver_id?: string;
  from_time?: string;
  to_time?: string;
  limit?: number;
  offset?: number;
}

export async function listShifts(
  params: ListShiftsParams = {}
): Promise<PaginatedResponse<ShiftResponse>> {
  const response = await apiClient.get<PaginatedResponse<ShiftResponse>>(
    "/api/shifts",
    { params }
  );
  return response.data;
}

export async function getShift(shiftId: string): Promise<ShiftResponse> {
  const response = await apiClient.get<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}`
  );
  return response.data;
}

export async function createShift(
  payload: ShiftCreatePayload,
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.post<ShiftResponse>("/api/shifts", payload, {
    headers: buildManagerHeaders(managerToken)
  });
  return response.data;
}

export async function updateShift(
  shiftId: string,
  payload: ShiftUpdatePayload,
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.patch<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}`,
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function assignDriverToShift(
  shiftId: string,
  driverId: string,
  actorId = "fleet_manager",
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.post<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}/assignments`,
    { driver_id: driverId, actor_id: actorId },
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function unassignDriverFromShift(
  shiftId: string,
  driverId: string,
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.delete<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}/assignments/${encodeURIComponent(driverId)}`,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function checkInDriver(
  shiftId: string,
  driverId: string,
  timestamp?: string,
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.post<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}/check-in`,
    { driver_id: driverId, ...(timestamp ? { timestamp } : {}) },
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function checkOutDriver(
  shiftId: string,
  driverId: string,
  timestamp?: string,
  managerToken?: string
): Promise<ShiftResponse> {
  const response = await apiClient.post<ShiftResponse>(
    `/api/shifts/${encodeURIComponent(shiftId)}/check-out`,
    { driver_id: driverId, ...(timestamp ? { timestamp } : {}) },
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function getShiftAnalyticsSummary(): Promise<ShiftAnalyticsSummary> {
  const response = await apiClient.get<ShiftAnalyticsSummary>(
    "/api/shifts/analytics/summary"
  );
  return response.data;
}

export async function getDriverShiftHistory(
  driverId: string,
  limit = 50,
  offset = 0
): Promise<PaginatedResponse<ShiftResponse>> {
  const response = await apiClient.get<PaginatedResponse<ShiftResponse>>(
    `/api/shifts/drivers/${encodeURIComponent(driverId)}/history`,
    { params: { limit, offset } }
  );
  return response.data;
}
