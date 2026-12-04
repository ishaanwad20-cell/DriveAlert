import { useCallback, useEffect, useState } from "react";

import { BackendApiError } from "../services/apiClient";
import { assignDeviceDriver, listDevices } from "../services/devicesService";
import {
  createDriver,
  listDrivers,
  updateDriver
} from "../services/driversService";
import { listSessions } from "../services/sessionsService";
import type {
  DeviceResponse,
  DriverCreatePayload,
  DriverResponse,
  DriverUpdatePayload,
  SessionResponse,
  ShiftStatus
} from "../types/api";
import { formatBackendWriteError } from "../utils/managementValidation";

export interface UseDriversManagementResult {
  drivers: DriverResponse[];
  allDevices: DeviceResponse[];
  devicesByDriver: Record<string, DeviceResponse[]>;
  activeSessionByDriver: Record<string, SessionResponse>;
  activeSessions: SessionResponse[];
  total: number;
  page: number;
  pageSize: number;
  setPage: (next: number) => void;
  setPageSize: (next: number) => void;
  loading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
  saveNewDriver: (payload: DriverCreatePayload) => Promise<DriverResponse>;
  saveDriverEdits: (
    driverId: string,
    payload: DriverUpdatePayload
  ) => Promise<DriverResponse>;
  assignDevice: (
    deviceId: string,
    driverId: string | null
  ) => Promise<DeviceResponse>;
}

export function useDrivers(
  shiftFilter: ShiftStatus | "ALL" = "ALL"
): UseDriversManagementResult {
  const [drivers, setDrivers] = useState<DriverResponse[]>([]);
  const [allDevices, setAllDevices] = useState<DeviceResponse[]>([]);
  const [devicesByDriver, setDevicesByDriver] = useState<
    Record<string, DeviceResponse[]>
  >({});
  const [activeSessionByDriver, setActiveSessionByDriver] = useState<
    Record<string, SessionResponse>
  >({});
  const [activeSessions, setActiveSessions] = useState<SessionResponse[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(10);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Reset to page 1 when shift filter or page size changes
  useEffect(() => {
    setPage(1);
  }, [shiftFilter, pageSize]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const offset = (page - 1) * pageSize;

    try {
      const driverPromise = listDrivers({
        shift_status: shiftFilter !== "ALL" ? shiftFilter : undefined,
        limit: pageSize,
        offset
      });
      const auxPromise = Promise.allSettled([
        listDevices({ limit: 200, offset: 0 }),
        listSessions({ status: "ACTIVE", limit: 200, offset: 0 })
      ]);

      const [driverRes, [devicesSettled, sessionsSettled]] = await Promise.all([
        driverPromise,
        auxPromise
      ]);

      setDrivers(driverRes.items);
      setTotal(driverRes.total);

      if (devicesSettled.status === "fulfilled") {
        setAllDevices(devicesSettled.value.items);
        const byDriver: Record<string, DeviceResponse[]> = {};
        for (const dev of devicesSettled.value.items) {
          if (!dev.assigned_driver_id) continue;
          if (!byDriver[dev.assigned_driver_id]) {
            byDriver[dev.assigned_driver_id] = [];
          }
          byDriver[dev.assigned_driver_id].push(dev);
        }
        setDevicesByDriver(byDriver);
      } else {
        setAllDevices([]);
        setDevicesByDriver({});
      }

      if (sessionsSettled.status === "fulfilled") {
        setActiveSessions(sessionsSettled.value.items);
        const byDriverSess: Record<string, SessionResponse> = {};
        for (const sess of sessionsSettled.value.items) {
          if (sess.driver_id && !byDriverSess[sess.driver_id]) {
            byDriverSess[sess.driver_id] = sess;
          }
        }
        setActiveSessionByDriver(byDriverSess);
      } else {
        setActiveSessions([]);
        setActiveSessionByDriver({});
      }
    } catch (err) {
      const apiErr = err as BackendApiError;
      setDrivers([]);
      setTotal(0);
      setError(
        formatBackendWriteError(
          apiErr?.statusCode ?? null,
          apiErr?.message || "Failed to load drivers"
        )
      );
    } finally {
      setLoading(false);
    }
  }, [shiftFilter, page, pageSize]);

  useEffect(() => {
    void load();
  }, [load]);

  const saveNewDriver = useCallback(
    async (payload: DriverCreatePayload) => {
      try {
        const created = await createDriver(payload);
        await load();
        return created;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to create driver"
          )
        );
      }
    },
    [load]
  );

  const saveDriverEdits = useCallback(
    async (driverId: string, payload: DriverUpdatePayload) => {
      try {
        const updated = await updateDriver(driverId, payload);
        await load();
        return updated;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to update driver"
          )
        );
      }
    },
    [load]
  );

  const assignDevice = useCallback(
    async (deviceId: string, driverId: string | null) => {
      try {
        const updated = await assignDeviceDriver(deviceId, {
          driver_id: driverId
        });
        await load();
        return updated;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to update device assignment"
          )
        );
      }
    },
    [load]
  );

  return {
    drivers,
    allDevices,
    devicesByDriver,
    activeSessionByDriver,
    activeSessions,
    total,
    page,
    pageSize,
    setPage,
    setPageSize,
    loading,
    error,
    refetch: load,
    saveNewDriver,
    saveDriverEdits,
    assignDevice
  };
}
