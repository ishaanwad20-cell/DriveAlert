import { apiClient } from "./apiClient";
import type {
  ConnectionStatus,
  DeviceAssignPayload,
  DeviceHeartbeatPayload,
  DeviceRegisterPayload,
  DeviceResponse,
  PaginatedResponse
} from "../types/api";

export interface ListDevicesParams {
  connection_status?: ConnectionStatus;
  limit?: number;
  offset?: number;
}

export async function listDevices(
  params: ListDevicesParams = {}
): Promise<PaginatedResponse<DeviceResponse>> {
  const response = await apiClient.get<PaginatedResponse<DeviceResponse>>(
    "/api/devices",
    { params }
  );
  return response.data;
}

export async function getDevice(deviceId: string): Promise<DeviceResponse> {
  const response = await apiClient.get<DeviceResponse>(
    `/api/devices/${encodeURIComponent(deviceId)}`
  );
  return response.data;
}

export async function registerDevice(
  payload: DeviceRegisterPayload
): Promise<DeviceResponse> {
  const response = await apiClient.post<DeviceResponse>(
    "/api/devices/register",
    payload
  );
  return response.data;
}

export async function sendDeviceHeartbeat(
  deviceId: string,
  payload: DeviceHeartbeatPayload
): Promise<DeviceResponse> {
  const response = await apiClient.post<DeviceResponse>(
    `/api/devices/${encodeURIComponent(deviceId)}/heartbeat`,
    payload
  );
  return response.data;
}

export async function assignDeviceDriver(
  deviceId: string,
  payload: DeviceAssignPayload
): Promise<DeviceResponse> {
  const response = await apiClient.patch<DeviceResponse>(
    `/api/devices/${encodeURIComponent(deviceId)}/assignment`,
    payload
  );
  return response.data;
}
