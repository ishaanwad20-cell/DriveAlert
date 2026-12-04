import { apiClient } from "./apiClient";
import type {
  DriverCreatePayload,
  DriverResponse,
  DriverUpdatePayload,
  PaginatedResponse,
  ShiftStatus
} from "../types/api";

export interface ListDriversParams {
  shift_status?: ShiftStatus;
  limit?: number;
  offset?: number;
}

export async function listDrivers(
  params: ListDriversParams = {}
): Promise<PaginatedResponse<DriverResponse>> {
  const response = await apiClient.get<PaginatedResponse<DriverResponse>>(
    "/api/drivers",
    { params }
  );
  return response.data;
}

export async function getDriver(driverId: string): Promise<DriverResponse> {
  const response = await apiClient.get<DriverResponse>(
    `/api/drivers/${encodeURIComponent(driverId)}`
  );
  return response.data;
}

export async function createDriver(
  payload: DriverCreatePayload
): Promise<DriverResponse> {
  const response = await apiClient.post<DriverResponse>("/api/drivers", payload);
  return response.data;
}

export async function updateDriver(
  driverId: string,
  payload: DriverUpdatePayload
): Promise<DriverResponse> {
  const response = await apiClient.patch<DriverResponse>(
    `/api/drivers/${encodeURIComponent(driverId)}`,
    payload
  );
  return response.data;
}
