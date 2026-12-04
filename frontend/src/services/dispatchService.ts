import { apiClient, buildManagerHeaders } from "./apiClient";
import type {
  DispatchAnalyticsSummary,
  DispatchAssignmentResponse,
  DispatchConfirmPayload,
  DispatchPolicyResponse,
  DispatchPriority,
  DispatchRecommendationResponse,
  DispatchRequestCreatePayload,
  DispatchRequestResponse,
  DispatchRequestStatus,
  DriverAvailabilityResponse,
  EmploymentStatus,
  PaginatedResponse
} from "../types/api";

export async function listDriverAvailability(
  availableOnly = false
): Promise<DriverAvailabilityResponse[]> {
  const response = await apiClient.get<DriverAvailabilityResponse[]>(
    "/api/availability",
    { params: { available_only: availableOnly } }
  );
  return response.data;
}

export async function getDriverAvailability(
  driverId: string
): Promise<DriverAvailabilityResponse> {
  const response = await apiClient.get<DriverAvailabilityResponse>(
    `/api/availability/${encodeURIComponent(driverId)}`
  );
  return response.data;
}

export async function updateDriverProfile(
  driverId: string,
  payload: {
    employment_status?: EmploymentStatus;
    qualifications?: string[];
    home_base?: string | null;
    notes?: string | null;
  },
  managerToken?: string
): Promise<DriverAvailabilityResponse> {
  const response = await apiClient.patch<DriverAvailabilityResponse>(
    `/api/availability/${encodeURIComponent(driverId)}/profile`,
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function getDispatchPolicy(): Promise<DispatchPolicyResponse> {
  const response = await apiClient.get<DispatchPolicyResponse>(
    "/api/dispatch/policy"
  );
  return response.data;
}

export async function getDispatchAnalytics(): Promise<DispatchAnalyticsSummary> {
  const response = await apiClient.get<DispatchAnalyticsSummary>(
    "/api/dispatch/analytics/summary"
  );
  return response.data;
}

export async function listDispatchRequests(params: {
  status?: DispatchRequestStatus;
  priority?: DispatchPriority;
  limit?: number;
  offset?: number;
} = {}): Promise<PaginatedResponse<DispatchRequestResponse>> {
  const response = await apiClient.get<
    PaginatedResponse<DispatchRequestResponse>
  >("/api/dispatch/requests", { params });
  return response.data;
}

export async function createDispatchRequest(
  payload: DispatchRequestCreatePayload,
  managerToken?: string
): Promise<DispatchRequestResponse> {
  const response = await apiClient.post<DispatchRequestResponse>(
    "/api/dispatch/requests",
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function getDispatchRecommendations(
  requestId: string,
  broadcast = false
): Promise<DispatchRecommendationResponse> {
  const response = await apiClient.get<DispatchRecommendationResponse>(
    `/api/dispatch/requests/${encodeURIComponent(requestId)}/recommendations`,
    { params: { broadcast } }
  );
  return response.data;
}

export async function confirmDispatchAssignment(
  requestId: string,
  payload: DispatchConfirmPayload,
  managerToken?: string
): Promise<DispatchAssignmentResponse> {
  const response = await apiClient.post<DispatchAssignmentResponse>(
    `/api/dispatch/requests/${encodeURIComponent(requestId)}/confirm`,
    payload,
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function completeDispatchRequest(
  requestId: string,
  managerToken?: string
): Promise<DispatchRequestResponse> {
  const response = await apiClient.post<DispatchRequestResponse>(
    `/api/dispatch/requests/${encodeURIComponent(requestId)}/complete`,
    {},
    { headers: buildManagerHeaders(managerToken) }
  );
  return response.data;
}

export async function listDispatchHistory(params: {
  driver_id?: string;
  request_id?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<PaginatedResponse<DispatchAssignmentResponse>> {
  const response = await apiClient.get<
    PaginatedResponse<DispatchAssignmentResponse>
  >("/api/dispatch/history", { params });
  return response.data;
}
