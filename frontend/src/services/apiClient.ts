import axios, { AxiosError, AxiosInstance } from "axios";

import { API_BASE_URL, API_TIMEOUT_MS } from "../config/env";

export class BackendApiError extends Error {
  readonly statusCode: number | null;
  readonly isNetworkError: boolean;
  readonly detail: string;

  constructor(
    message: string,
    options: {
      statusCode?: number | null;
      isNetworkError?: boolean;
      detail?: string;
    } = {}
  ) {
    super(message);
    this.name = "BackendApiError";
    this.statusCode = options.statusCode ?? null;
    this.isNetworkError = Boolean(options.isNetworkError);
    this.detail = options.detail ?? message;
  }
}

export function normalizeApiError(error: unknown): BackendApiError {
  if (error instanceof BackendApiError) {
    return error;
  }

  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<{ detail?: string }>;
    const statusCode = axiosErr.response?.status ?? null;
    const isNetworkError = !axiosErr.response;
    const serverDetail =
      typeof axiosErr.response?.data?.detail === "string"
        ? axiosErr.response.data.detail
        : undefined;

    if (isNetworkError) {
      return new BackendApiError(
        `Unable to reach DriveAlert backend at ${API_BASE_URL}`,
        { statusCode: null, isNetworkError: true, detail: axiosErr.message }
      );
    }

    return new BackendApiError(
      serverDetail || axiosErr.message || `HTTP ${statusCode}`,
      { statusCode, isNetworkError: false, detail: serverDetail }
    );
  }

  return new BackendApiError(
    error instanceof Error ? error.message : "Unexpected client error",
    { isNetworkError: false }
  );
}

export function buildManagerHeaders(managerToken?: string): Record<string, string> {
  if (managerToken && managerToken.trim().length > 0) {
    return {
      Authorization: `Bearer ${managerToken.trim()}`,
      "X-Client-Role": "manager"
    };
  }
  return {
    "X-Client-Role": "manager"
  };
}

export const apiClient: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  timeout: API_TIMEOUT_MS,
  headers: {
    "Content-Type": "application/json"
  }
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => Promise.reject(normalizeApiError(error))
);
