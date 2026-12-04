import { useCallback, useEffect, useState } from "react";

import { BackendApiError } from "../services/apiClient";
import { getDevice } from "../services/devicesService";
import { listMonitoringEvents } from "../services/monitoringService";
import { listSessions } from "../services/sessionsService";
import type {
  DeviceResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api";
import { formatBackendWriteError } from "../utils/managementValidation";

export interface DeviceDetailData {
  device: DeviceResponse | null;
  sessions: SessionResponse[];
  recentEvents: MonitoringEventResponse[];
  loading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
}

export function useDeviceDetail(deviceId: string | null): DeviceDetailData {
  const [device, setDevice] = useState<DeviceResponse | null>(null);
  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [recentEvents, setRecentEvents] = useState<MonitoringEventResponse[]>(
    []
  );
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!deviceId) {
      setDevice(null);
      setSessions([]);
      setRecentEvents([]);
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const record = await getDevice(deviceId);
      setDevice(record);

      const [sessRes, evRes] = await Promise.allSettled([
        listSessions({ device_id: deviceId, limit: 10, offset: 0 }),
        listMonitoringEvents({ device_id: deviceId, limit: 5, offset: 0 })
      ]);

      setSessions(sessRes.status === "fulfilled" ? sessRes.value.items : []);
      setRecentEvents(evRes.status === "fulfilled" ? evRes.value.items : []);
    } catch (err) {
      const apiErr = err as BackendApiError;
      setDevice(null);
      setSessions([]);
      setRecentEvents([]);
      setError(
        formatBackendWriteError(
          apiErr?.statusCode ?? null,
          apiErr?.message || "Failed to load device details"
        )
      );
    } finally {
      setLoading(false);
    }
  }, [deviceId]);

  useEffect(() => {
    void load();
  }, [load]);

  return {
    device,
    sessions,
    recentEvents,
    loading,
    error,
    refetch: load
  };
}
