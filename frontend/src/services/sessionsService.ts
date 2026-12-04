import { apiClient } from "./apiClient";
import type {
  PaginatedResponse,
  SessionEndPayload,
  SessionResponse,
  SessionStartPayload,
  SessionStatus
} from "../types/api";

export interface ListSessionsParams {
  driver_id?: string;
  device_id?: string;
  status?: SessionStatus;
  limit?: number;
  offset?: number;
}

export async function listSessions(
  params: ListSessionsParams = {}
): Promise<PaginatedResponse<SessionResponse>> {
  const response = await apiClient.get<PaginatedResponse<SessionResponse>>(
    "/api/sessions",
    { params }
  );
  return response.data;
}

export async function getSession(sessionId: string): Promise<SessionResponse> {
  const response = await apiClient.get<SessionResponse>(
    `/api/sessions/${encodeURIComponent(sessionId)}`
  );
  return response.data;
}

export async function startSession(
  payload: SessionStartPayload
): Promise<SessionResponse> {
  const response = await apiClient.post<SessionResponse>(
    "/api/sessions/start",
    payload
  );
  return response.data;
}

export async function endSession(
  sessionId: string,
  payload: SessionEndPayload = {}
): Promise<SessionResponse> {
  const response = await apiClient.post<SessionResponse>(
    `/api/sessions/${encodeURIComponent(sessionId)}/end`,
    payload
  );
  return response.data;
}
