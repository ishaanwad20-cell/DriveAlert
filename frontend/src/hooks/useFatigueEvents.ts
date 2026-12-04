import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useFleetRealtime } from "../hooks/useFleetRealtime";
import {
  acknowledgeAlert,
  listAlerts,
  resolveAlert
} from "../services/alertsService";
import { BackendApiError } from "../services/apiClient";
import { listDrivers } from "../services/driversService";
import { listMonitoringEvents } from "../services/monitoringService";
import type {
  AcknowledgementStatus,
  AlertActionPayload,
  AlertLevel,
  AlertResponse,
  DriverResponse,
  MonitoringEventResponse
} from "../types/api";
import { formatBackendWriteError } from "../utils/managementValidation";
import {
  upsertAlertIfNewer,
  upsertMonitoringEventBounded
} from "../utils/realtimeReducers";

const FALLBACK_POLL_INTERVAL_MS = 30_000;

export function useFatigueEvents(options?: {
  statusFilter?: AcknowledgementStatus | "ALL";
  levelFilter?: AlertLevel | "ALL";
}) {
  const statusFilter = options?.statusFilter ?? "ALL";
  const levelFilter = options?.levelFilter ?? "ALL";
  const realtime = useFleetRealtime();

  const [alerts, setAlerts] = useState<AlertResponse[]>([]);
  const [events, setEvents] = useState<MonitoringEventResponse[]>([]);
  const [driverLookup, setDriverLookup] = useState<
    Record<string, DriverResponse>
  >({});
  const [alertsTotal, setAlertsTotal] = useState<number>(0);
  const [eventsTotal, setEventsTotal] = useState<number>(0);

  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);

  const inFlightRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);

  const loadSnapshot = useCallback(async () => {
    if (inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    setRefreshing(true);

    try {
      const [alertsRes, eventsRes, driversSettled] = await Promise.all([
        listAlerts({
          acknowledgement_status:
            statusFilter !== "ALL" ? statusFilter : undefined,
          level: levelFilter !== "ALL" ? levelFilter : undefined,
          limit: 100,
          offset: 0
        }),
        listMonitoringEvents({
          alert_level: levelFilter !== "ALL" ? levelFilter : undefined,
          limit: 100,
          offset: 0
        }),
        listDrivers({ limit: 200, offset: 0 }).catch(() => null)
      ]);

      if (!mountedRef.current) {
        return;
      }

      setAlerts(alertsRes.items);
      setAlertsTotal(alertsRes.total);
      setEvents(eventsRes.items);
      setEventsTotal(eventsRes.total);

      if (driversSettled) {
        const map: Record<string, DriverResponse> = {};
        for (const drv of driversSettled.items) {
          map[drv.driver_id] = drv;
        }
        setDriverLookup(map);
      }

      setError(null);
      setLastSyncedAt(new Date().toISOString());
    } catch (err) {
      if (!mountedRef.current) {
        return;
      }
      const apiErr = err as BackendApiError;
      setError(
        formatBackendWriteError(
          apiErr?.statusCode ?? null,
          apiErr?.message || "Failed to load alerts and monitoring events"
        )
      );
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [statusFilter, levelFilter]);

  useEffect(() => {
    mountedRef.current = true;
    void loadSnapshot();
    return () => {
      mountedRef.current = false;
    };
  }, [loadSnapshot]);

  useEffect(() => {
    if (realtime.reconnectSeq > 0) {
      void loadSnapshot();
    }
  }, [realtime.reconnectSeq, loadSnapshot]);

  const fallbackPollingActive = realtime.connectionState !== "CONNECTED";
  useEffect(() => {
    if (!fallbackPollingActive) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      void loadSnapshot();
    }, FALLBACK_POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [fallbackPollingActive, loadSnapshot]);

  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      if (
        msg.event_type === "fatigue_alert_created" ||
        msg.event_type === "alert_acknowledged" ||
        msg.event_type === "alert_resolved"
      ) {
        setAlerts((prev) => {
          const { items, isNew } = upsertAlertIfNewer(prev, msg.data);
          if (isNew) {
            setAlertsTotal((t) => t + 1);
          }
          return items;
        });
        setLastSyncedAt(msg.timestamp);
      } else if (msg.event_type === "monitoring_event") {
        setEvents((prev) => {
          const { items, isNew } = upsertMonitoringEventBounded(prev, msg.data);
          if (isNew) {
            setEventsTotal((t) => t + 1);
          }
          return items;
        });
        setLastSyncedAt(msg.timestamp);
      }
    });
  }, [realtime]);

  const visibleAlerts = useMemo(() => {
    return alerts.filter((alert) => {
      if (
        statusFilter !== "ALL" &&
        alert.acknowledgement_status !== statusFilter
      ) {
        return false;
      }
      if (levelFilter !== "ALL" && alert.level !== levelFilter) {
        return false;
      }
      return true;
    });
  }, [alerts, statusFilter, levelFilter]);

  const visibleEvents = useMemo(() => {
    return events.filter((ev) => {
      if (levelFilter !== "ALL" && ev.alert_level !== levelFilter) {
        return false;
      }
      return true;
    });
  }, [events, levelFilter]);

  const acknowledgeAlertAction = useCallback(
    async (
      alertId: string,
      payload: AlertActionPayload,
      managerToken?: string
    ) => {
      try {
        const updated = await acknowledgeAlert(alertId, payload, managerToken);
        setAlerts((prev) => upsertAlertIfNewer(prev, updated).items);
        return updated;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to acknowledge alert"
          )
        );
      }
    },
    []
  );

  const resolveAlertAction = useCallback(
    async (
      alertId: string,
      payload: AlertActionPayload,
      managerToken?: string
    ) => {
      try {
        const updated = await resolveAlert(alertId, payload, managerToken);
        setAlerts((prev) => upsertAlertIfNewer(prev, updated).items);
        return updated;
      } catch (err) {
        const apiErr = err as BackendApiError;
        throw new Error(
          formatBackendWriteError(
            apiErr?.statusCode ?? null,
            apiErr?.message || "Failed to resolve alert"
          )
        );
      }
    },
    []
  );

  return {
    alerts: visibleAlerts,
    events: visibleEvents,
    driverLookup,
    alertsTotal,
    eventsTotal,
    loading,
    refreshing,
    error,
    lastSyncedAt,
    wsConnectionState: realtime.connectionState,
    refresh: loadSnapshot,
    acknowledgeAlertAction,
    resolveAlertAction
  };
}
