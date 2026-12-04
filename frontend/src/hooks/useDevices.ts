import { useCallback, useEffect, useState } from "react";

import { BackendApiError } from "../services/apiClient";
import {
  assignDeviceDriver,
  listDevices,
  registerDevice
} from "../services/devicesService";
import { listDrivers } from "../services/driversService";
import { listSessions } from "../services/sessionsService";
import type {
  ConnectionStatus,
  DeviceRegisterPayload,
  DeviceResponse,
  DriverResponse,
  SessionResponse
} from "../types/api";
import { formatBackendWriteError } from "../utils/managementValidation";

export interface UseDevicesManagementResult {
  devices: DeviceResponse[];
  allDevices: DeviceResponse[];
  drivers: DriverResponse[];
  driverLookup: Record<string, DriverResponse>;
  activeSessions: SessionResponse[];
  total: number;
  page: number;
  pageSize: number;
  setPage: (next: number) => void;
  setPageSize: (next: number) => void;
  loading: boolean;
  error: string | null;
  refetch: () => Promise<void>;
  registerDeviceAction: (
    payload: DeviceRegisterPayload
  ) => Promise<DeviceResponse>;
  assignDriverAction: (
    deviceId: string,
    driverId: string | null
  ) => Promise<DeviceResponse>;
}

export function useDevices(
  connectionFilter: ConnectionStatus | "ALL" = "ALL"
): UseDevicesManagementResult {
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [allDevices, setAllDevices] = useState<DeviceResponse[]>([]);
  const [drivers, setDrivers] = useState<DriverResponse[]>([]);
  const [driverLookup, setDriverLookup] = useState<
    Record<string, DriverResponse>
  >({});
  const [activeSessions, setActiveSessions] = useState<SessionResponse[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(10);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setPage(1);
  }, [connectionFilter, pageSize]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const offset = (page - 1) * pageSize;

    try {
      const devPromise = listDevices({
        connection_status:
          connectionFilter !== "ALL" ? connectionFilter : undefined,
        limit: pageSize,
        offset
      });
      const auxPromise = Promise.allSettled([
        listDrivers({ limit: 200, offset: 0 }),
        listDevices({ limit: 200, offset: 0 }),
        listSessions({ status: "ACTIVE", limit: 200, offset: 0 })
      ]);

      const [devRes, [drvSettled, allDevSettled, sessSettled]] =
        await Promise.all([devPromise, auxPromise]);

      setDevices(devRes.items);
      setTotal(devRes.total);

      if (drvSettled.status === "fulfilled") {
        setDrivers(drvSettled.value.items);
        const lookup: Record<string, DriverResponse> = {};
        for (const drv of drvSettled.value.items) {
          lookup[drv.driver_id] = drv;
        }
        setDriverLookup(lookup);
      } else {
        setDrivers([]);
        setDriverLookup({});
      }

      if (allDevSettled.status === "fulfilled") {
        setAllDevices(allDevSettled.value.items);
      } else {
        setAllDevices(devRes.items);
      }

      if (sessSettled.status === "fulfilled") {
        setActiveSessions(sessSettled.value.items);
      } else {
        setActiveSessions([]);
      }
    } catch (err) {
      const apiErr = err as BackendApiError;
      setDevices([]);
      setAllDevices([]);
      setDriverLookup({});
      setTotal(0);
      setError(
        formatBackendWriteError(
          apiErr?.statusCode ?? null,
          apiErr?.message || "Failed to load devices"
        )
      );
    } finally {
      setLoading(false);
    }
  }, [connectionFilter, page, pageSize]);

  useEffect(() => {
    void load();
  }, [load]);

  const registerDeviceAction = useCallback(
    async (payload: DeviceRegisterPayload) => {
      try {
        const res = await registerDevice(payload);
        await load();
        return res;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to register device"
          )
        );
      }
    },
    [load]
  );

  const assignDriverAction = useCallback(
    async (deviceId: string, driverId: string | null) => {
      try {
        const res = await assignDeviceDriver(deviceId, { driver_id: driverId });
        await load();
        return res;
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
    devices,
    allDevices,
    drivers,
    driverLookup,
    activeSessions,
    total,
    page,
    pageSize,
    setPage,
    setPageSize,
    loading,
    error,
    refetch: load,
    registerDeviceAction,
    assignDriverAction
  };
}
