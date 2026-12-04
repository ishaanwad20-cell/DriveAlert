import { useCallback, useEffect, useState } from "react";

import { useFleetRealtimeContext } from "../context/FleetRealtimeContext";
import { normalizeApiError } from "../services/apiClient";
import { listDrivers } from "../services/driversService";
import {
  assignDriverToShift,
  checkInDriver,
  checkOutDriver,
  createShift,
  getDriverShiftHistory,
  getShiftAnalyticsSummary,
  listShifts,
  unassignDriverFromShift,
  updateShift
} from "../services/shiftsService";
import type {
  DriverResponse,
  ShiftAnalyticsSummary,
  ShiftCreatePayload,
  ShiftResponse,
  ShiftUpdatePayload
} from "../types/api";
import { upsertShiftIfNewer } from "../utils/realtimeReducers";

export function useShifts() {
  const realtime = useFleetRealtimeContext();
  const [shifts, setShifts] = useState<ShiftResponse[]>([]);
  const [drivers, setDrivers] = useState<DriverResponse[]>([]);
  const [analytics, setAnalytics] = useState<ShiftAnalyticsSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [shiftsRes, driversRes, summaryRes] = await Promise.all([
        listShifts({ limit: 100, offset: 0 }),
        listDrivers({ limit: 200, offset: 0 }),
        getShiftAnalyticsSummary()
      ]);
      setShifts(shiftsRes.items);
      setDrivers(driversRes.items);
      setAnalytics(summaryRes);
      setError(null);
    } catch (err) {
      setError(normalizeApiError(err).message);
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshAnalytics = useCallback(async () => {
    try {
      const summary = await getShiftAnalyticsSummary();
      setAnalytics(summary);
    } catch {
      // Retain last analytics snapshot cleanly if transient error occurs
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      switch (msg.event_type) {
        case "shift_created":
        case "shift_updated":
        case "shift_started":
        case "shift_completed":
          setShifts((prev) => upsertShiftIfNewer(prev, msg.data).items);
          void refreshAnalytics();
          break;
        case "driver_checked_in":
        case "driver_checked_out":
        case "driver_assignment_changed":
          if (msg.data.shift) {
            const incomingShift = msg.data.shift;
            setShifts((prev) => upsertShiftIfNewer(prev, incomingShift).items);
          }
          void refreshAnalytics();
          break;
      }
    });
  }, [realtime, refreshAnalytics]);

  const handleCreateShift = useCallback(
    async (payload: ShiftCreatePayload) => {
      setActionError(null);
      try {
        const created = await createShift(payload);
        setShifts((prev) => upsertShiftIfNewer(prev, created).items);
        await refreshAnalytics();
        return created;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const handleUpdateShift = useCallback(
    async (shiftId: string, payload: ShiftUpdatePayload) => {
      setActionError(null);
      try {
        const updated = await updateShift(shiftId, payload);
        setShifts((prev) => upsertShiftIfNewer(prev, updated).items);
        await refreshAnalytics();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const handleAssignDriver = useCallback(
    async (shiftId: string, driverId: string) => {
      setActionError(null);
      try {
        const updated = await assignDriverToShift(shiftId, driverId);
        setShifts((prev) => upsertShiftIfNewer(prev, updated).items);
        await refreshAnalytics();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const handleUnassignDriver = useCallback(
    async (shiftId: string, driverId: string) => {
      setActionError(null);
      try {
        const updated = await unassignDriverFromShift(shiftId, driverId);
        setShifts((prev) => upsertShiftIfNewer(prev, updated).items);
        await refreshAnalytics();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const handleCheckIn = useCallback(
    async (shiftId: string, driverId: string) => {
      setActionError(null);
      try {
        const updated = await checkInDriver(shiftId, driverId);
        setShifts((prev) => upsertShiftIfNewer(prev, updated).items);
        await refreshAnalytics();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const handleCheckOut = useCallback(
    async (shiftId: string, driverId: string) => {
      setActionError(null);
      try {
        const updated = await checkOutDriver(shiftId, driverId);
        setShifts((prev) => upsertShiftIfNewer(prev, updated).items);
        await refreshAnalytics();
        return updated;
      } catch (err) {
        const normalized = normalizeApiError(err);
        setActionError(normalized.message);
        throw normalized;
      }
    },
    [refreshAnalytics]
  );

  const fetchHistoryForDriver = useCallback(async (driverId: string) => {
    const res = await getDriverShiftHistory(driverId, 50, 0);
    return res.items;
  }, []);

  return {
    shifts,
    drivers,
    analytics,
    loading,
    error,
    actionError,
    setActionError,
    wsConnectionState: realtime.connectionState,
    refreshAll: loadAll,
    createShift: handleCreateShift,
    updateShift: handleUpdateShift,
    assignDriver: handleAssignDriver,
    unassignDriver: handleUnassignDriver,
    checkInDriver: handleCheckIn,
    checkOutDriver: handleCheckOut,
    fetchDriverHistory: fetchHistoryForDriver
  };
}
