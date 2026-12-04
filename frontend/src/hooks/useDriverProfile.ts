import { useCallback, useEffect, useState } from "react";

import { listAlerts } from "../services/alertsService";
import { BackendApiError } from "../services/apiClient";
import { listDevices } from "../services/devicesService";
import { getDriver } from "../services/driversService";
import { listMonitoringEvents } from "../services/monitoringService";
import { listSessions } from "../services/sessionsService";
import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api";
import { formatBackendWriteError } from "../utils/managementValidation";

export interface DriverProfileData {
  driver: DriverResponse | null;
  assignedDevices: DeviceResponse[];
  sessions: SessionResponse[];
  events: MonitoringEventResponse[];
  openAlerts: AlertResponse[];
  loading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
}

export function useDriverProfile(driverId: string | null): DriverProfileData {
  const [driver, setDriver] = useState<DriverResponse | null>(null);
  const [assignedDevices, setAssignedDevices] = useState<DeviceResponse[]>([]);
  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [events, setEvents] = useState<MonitoringEventResponse[]>([]);
  const [openAlerts, setOpenAlerts] = useState<AlertResponse[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!driverId) {
      setDriver(null);
      setAssignedDevices([]);
      setSessions([]);
      setEvents([]);
      setOpenAlerts([]);
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const driverRecord = await getDriver(driverId);
      setDriver(driverRecord);

      const [devRes, sessRes, evRes, alertRes] = await Promise.allSettled([
        listDevices({ limit: 200, offset: 0 }),
        listSessions({ driver_id: driverId, limit: 10, offset: 0 }),
        listMonitoringEvents({ driver_id: driverId, limit: 10, offset: 0 }),
        listAlerts({ driver_id: driverId, limit: 20, offset: 0 })
      ]);

      setAssignedDevices(
        devRes.status === "fulfilled"
          ? devRes.value.items.filter((d) => d.assigned_driver_id === driverId)
          : []
      );
      setSessions(sessRes.status === "fulfilled" ? sessRes.value.items : []);
      setEvents(evRes.status === "fulfilled" ? evRes.value.items : []);
      setOpenAlerts(
        alertRes.status === "fulfilled"
          ? alertRes.value.items.filter(
              (a) => a.acknowledgement_status !== "RESOLVED"
            )
          : []
      );
    } catch (err) {
      const apiErr = err as BackendApiError;
      setDriver(null);
      setAssignedDevices([]);
      setSessions([]);
      setEvents([]);
      setOpenAlerts([]);
      setError(
        formatBackendWriteError(
          apiErr?.statusCode ?? null,
          apiErr?.message || "Failed to load driver profile"
        )
      );
    } finally {
      setLoading(false);
    }
  }, [driverId]);

  useEffect(() => {
    void load();
  }, [load]);

  return {
    driver,
    assignedDevices,
    sessions,
    events,
    openAlerts,
    loading,
    error,
    refetch: load
  };
}
