import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { DEMO_FALLBACK_ENABLED } from "../config/env";
import { useFleetRealtime } from "../hooks/useFleetRealtime";
import { listAlerts } from "../services/alertsService";
import { BackendApiError } from "../services/apiClient";
import {
  DEMO_ALERTS,
  DEMO_DEVICES,
  DEMO_DRIVERS,
  DEMO_EVENTS,
  DEMO_SESSIONS
} from "../services/demoData";
import { listDevices } from "../services/devicesService";
import { getDispatchAnalytics } from "../services/dispatchService";
import { listDrivers } from "../services/driversService";
import {
  fetchBackendHealth,
  listMonitoringEvents
} from "../services/monitoringService";
import { listSessions } from "../services/sessionsService";
import { getShiftAnalyticsSummary } from "../services/shiftsService";
import type {
  AlertResponse,
  DeviceResponse,
  DispatchAnalyticsSummary,
  DriverResponse,
  HealthResponse,
  MonitoringEventResponse,
  SessionResponse,
  ShiftAnalyticsSummary
} from "../types/api";
import type { FleetWebSocketConnectionState } from "../types/websocket";
import {
  aggregateMonitoringEventsChart,
  buildRecentActivityFeed,
  computeOverviewKpis,
  type ActivityChartSeries,
  type ActivityFeedItem,
  type OverviewKpiSummary
} from "../utils/overviewAggregation";
import {
  upsertAlertIfNewer,
  upsertDeviceIfNewer,
  upsertDriverIfNewer,
  upsertMonitoringEventBounded,
  upsertSessionIfNewer
} from "../utils/realtimeReducers";

export interface SectionState<T> {
  data: T;
  loading: boolean;
  error: string | null;
}

export interface OverviewDashboardState {
  health: SectionState<HealthResponse | null>;
  drivers: SectionState<{ items: DriverResponse[]; total: number }>;
  devices: SectionState<{ items: DeviceResponse[]; total: number }>;
  sessions: SectionState<{
    recentItems: SessionResponse[];
    activeTotal: number;
    total: number;
  }>;
  alerts: SectionState<{ items: AlertResponse[]; total: number }>;
  events: SectionState<{ items: MonitoringEventResponse[]; total: number }>;
  shiftAnalytics: SectionState<ShiftAnalyticsSummary | null>;
  dispatchAnalytics: SectionState<DispatchAnalyticsSummary | null>;
  kpis: OverviewKpiSummary;
  chartSeries: ActivityChartSeries;
  activityFeed: ActivityFeedItem[];
  driverLookup: Record<string, DriverResponse>;
  isDemo: boolean;
  backendOnline: boolean;
  offlineError: string | null;
  isRefreshing: boolean;
  lastRefreshedAt: string | null;
  wsConnectionState: FleetWebSocketConnectionState;
  fallbackPollingActive: boolean;
  refreshNow: () => Promise<void>;
}

// Slower fallback poll ONLY active when WebSocket is disconnected
const FALLBACK_POLL_INTERVAL_MS = 30_000;

function extractErrorMessage(reason: unknown, fallback: string): string {
  if (reason instanceof BackendApiError) {
    return reason.message;
  }
  if (reason instanceof Error) {
    return reason.message;
  }
  return fallback;
}

function isNetworkFailure(reason: unknown): boolean {
  return reason instanceof BackendApiError && reason.isNetworkError;
}

export function useOverviewSnapshot(): OverviewDashboardState {
  const realtime = useFleetRealtime();

  const [health, setHealth] = useState<SectionState<HealthResponse | null>>({
    data: null,
    loading: true,
    error: null
  });
  const [drivers, setDrivers] = useState<
    SectionState<{ items: DriverResponse[]; total: number }>
  >({
    data: { items: [], total: 0 },
    loading: true,
    error: null
  });
  const [devices, setDevices] = useState<
    SectionState<{ items: DeviceResponse[]; total: number }>
  >({
    data: { items: [], total: 0 },
    loading: true,
    error: null
  });
  const [sessions, setSessions] = useState<
    SectionState<{
      recentItems: SessionResponse[];
      activeTotal: number;
      total: number;
    }>
  >({
    data: { recentItems: [], activeTotal: 0, total: 0 },
    loading: true,
    error: null
  });
  const [alerts, setAlerts] = useState<
    SectionState<{ items: AlertResponse[]; total: number }>
  >({
    data: { items: [], total: 0 },
    loading: true,
    error: null
  });
  const [events, setEvents] = useState<
    SectionState<{ items: MonitoringEventResponse[]; total: number }>
  >({
    data: { items: [], total: 0 },
    loading: true,
    error: null
  });
  const [shiftAnalytics, setShiftAnalytics] = useState<
    SectionState<ShiftAnalyticsSummary | null>
  >({
    data: null,
    loading: true,
    error: null
  });
  const [dispatchAnalytics, setDispatchAnalytics] = useState<
    SectionState<DispatchAnalyticsSummary | null>
  >({
    data: null,
    loading: true,
    error: null
  });

  const [isDemo, setIsDemo] = useState<boolean>(false);
  const [backendOnline, setBackendOnline] = useState<boolean>(false);
  const [offlineError, setOfflineError] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [lastRefreshedAt, setLastRefreshedAt] = useState<string | null>(null);

  const inFlightRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const isDemoRef = useRef<boolean>(false);

  useEffect(() => {
    isDemoRef.current = isDemo;
  }, [isDemo]);

  const loadAll = useCallback(async () => {
    if (inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    setIsRefreshing(true);

    try {
      const [
        healthRes,
        driversRes,
        devicesRes,
        activeSessionsRes,
        recentSessionsRes,
        alertsRes,
        eventsRes,
        shiftSumRes,
        dispatchSumRes
      ] = await Promise.allSettled([
        fetchBackendHealth(),
        listDrivers({ limit: 200, offset: 0 }),
        listDevices({ limit: 200, offset: 0 }),
        listSessions({ status: "ACTIVE", limit: 1, offset: 0 }),
        listSessions({ limit: 20, offset: 0 }),
        listAlerts({ limit: 200, offset: 0 }),
        listMonitoringEvents({ limit: 200, offset: 0 }),
        getShiftAnalyticsSummary(),
        getDispatchAnalytics()
      ]);

      if (!mountedRef.current) {
        return;
      }

      const settled = [
        healthRes,
        driversRes,
        devicesRes,
        activeSessionsRes,
        recentSessionsRes,
        alertsRes,
        eventsRes,
        shiftSumRes,
        dispatchSumRes
      ];

      const anySucceeded = settled.some((res) => res.status === "fulfilled");
      const allNetworkFailures = settled.every(
        (res) => res.status === "rejected" && isNetworkFailure(res.reason)
      );

      if (!anySucceeded && allNetworkFailures) {
        const netMsg = extractErrorMessage(
          healthRes.status === "rejected" ? healthRes.reason : null,
          "Backend unreachable"
        );
        setBackendOnline(false);
        setOfflineError(netMsg);

        if (DEMO_FALLBACK_ENABLED) {
          setIsDemo(true);
          setHealth({ data: null, loading: false, error: netMsg });
          setDrivers({
            data: { items: DEMO_DRIVERS, total: DEMO_DRIVERS.length },
            loading: false,
            error: null
          });
          setDevices({
            data: { items: DEMO_DEVICES, total: DEMO_DEVICES.length },
            loading: false,
            error: null
          });
          setSessions({
            data: {
              recentItems: DEMO_SESSIONS,
              activeTotal: DEMO_SESSIONS.filter((s) => s.status === "ACTIVE")
                .length,
              total: DEMO_SESSIONS.length
            },
            loading: false,
            error: null
          });
          setAlerts({
            data: { items: DEMO_ALERTS, total: DEMO_ALERTS.length },
            loading: false,
            error: null
          });
          setEvents({
            data: { items: DEMO_EVENTS, total: DEMO_EVENTS.length },
            loading: false,
            error: null
          });
          setShiftAnalytics({ data: null, loading: false, error: null });
          setDispatchAnalytics({ data: null, loading: false, error: null });
        } else {
          setIsDemo(false);
          setHealth({ data: null, loading: false, error: netMsg });
          setDrivers({ data: { items: [], total: 0 }, loading: false, error: netMsg });
          setDevices({ data: { items: [], total: 0 }, loading: false, error: netMsg });
          setSessions({
            data: { recentItems: [], activeTotal: 0, total: 0 },
            loading: false,
            error: netMsg
          });
          setAlerts({ data: { items: [], total: 0 }, loading: false, error: netMsg });
          setEvents({ data: { items: [], total: 0 }, loading: false, error: netMsg });
          setShiftAnalytics({ data: null, loading: false, error: netMsg });
          setDispatchAnalytics({ data: null, loading: false, error: netMsg });
        }
        setLastRefreshedAt(new Date().toISOString());
        return;
      }

      setIsDemo(false);
      setBackendOnline(true);
      setOfflineError(null);

      setHealth(
        healthRes.status === "fulfilled"
          ? { data: healthRes.value, loading: false, error: null }
          : {
              data: null,
              loading: false,
              error: extractErrorMessage(healthRes.reason, "Health check failed")
            }
      );

      setDrivers(
        driversRes.status === "fulfilled"
          ? {
              data: {
                items: driversRes.value.items,
                total: driversRes.value.total
              },
              loading: false,
              error: null
            }
          : {
              data: { items: [], total: 0 },
              loading: false,
              error: extractErrorMessage(driversRes.reason, "Failed to load drivers")
            }
      );

      setDevices(
        devicesRes.status === "fulfilled"
          ? {
              data: {
                items: devicesRes.value.items,
                total: devicesRes.value.total
              },
              loading: false,
              error: null
            }
          : {
              data: { items: [], total: 0 },
              loading: false,
              error: extractErrorMessage(devicesRes.reason, "Failed to load devices")
            }
      );

      if (
        activeSessionsRes.status === "fulfilled" &&
        recentSessionsRes.status === "fulfilled"
      ) {
        setSessions({
          data: {
            recentItems: recentSessionsRes.value.items,
            activeTotal: activeSessionsRes.value.total,
            total: recentSessionsRes.value.total
          },
          loading: false,
          error: null
        });
      } else {
        const sessErr =
          activeSessionsRes.status === "rejected"
            ? activeSessionsRes.reason
            : recentSessionsRes.status === "rejected"
              ? recentSessionsRes.reason
              : null;
        setSessions({
          data: { recentItems: [], activeTotal: 0, total: 0 },
          loading: false,
          error: extractErrorMessage(sessErr, "Failed to load sessions")
        });
      }

      setAlerts(
        alertsRes.status === "fulfilled"
          ? {
              data: { items: alertsRes.value.items, total: alertsRes.value.total },
              loading: false,
              error: null
            }
          : {
              data: { items: [], total: 0 },
              loading: false,
              error: extractErrorMessage(alertsRes.reason, "Failed to load alerts")
            }
      );

      setEvents(
        eventsRes.status === "fulfilled"
          ? {
              data: { items: eventsRes.value.items, total: eventsRes.value.total },
              loading: false,
              error: null
            }
          : {
              data: { items: [], total: 0 },
              loading: false,
              error: extractErrorMessage(eventsRes.reason, "Failed to load events")
            }
      );

      setShiftAnalytics(
        shiftSumRes.status === "fulfilled"
          ? { data: shiftSumRes.value, loading: false, error: null }
          : {
              data: null,
              loading: false,
              error: extractErrorMessage(
                shiftSumRes.reason,
                "Failed to load shift analytics"
              )
            }
      );

      setDispatchAnalytics(
        dispatchSumRes.status === "fulfilled"
          ? { data: dispatchSumRes.value, loading: false, error: null }
          : {
              data: null,
              loading: false,
              error: extractErrorMessage(
                dispatchSumRes.reason,
                "Failed to load dispatch analytics"
              )
            }
      );

      setLastRefreshedAt(new Date().toISOString());
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) {
        setIsRefreshing(false);
      }
    }
  }, []);

  // 1. Initial authoritative REST load
  useEffect(() => {
    mountedRef.current = true;
    void loadAll();
    return () => {
      mountedRef.current = false;
    };
  }, [loadAll]);

  // 2. Reconcile missed events via REST whenever WebSocket recovers after a drop
  useEffect(() => {
    if (realtime.reconnectSeq > 0) {
      void loadAll();
    }
  }, [realtime.reconnectSeq, loadAll]);

  // 3. Slower fallback polling ONLY when WebSocket is unavailable
  const fallbackPollingActive = realtime.connectionState !== "CONNECTED";
  useEffect(() => {
    if (!fallbackPollingActive) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      void loadAll();
    }, FALLBACK_POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [fallbackPollingActive, loadAll]);

  const refreshOperationalSummaries = useCallback(async () => {
    try {
      const [shiftRes, dispatchRes] = await Promise.allSettled([
        getShiftAnalyticsSummary(),
        getDispatchAnalytics()
      ]);
      if (!mountedRef.current) return;
      if (shiftRes.status === "fulfilled") {
        setShiftAnalytics({ data: shiftRes.value, loading: false, error: null });
      }
      if (dispatchRes.status === "fulfilled") {
        setDispatchAnalytics({
          data: dispatchRes.value,
          loading: false,
          error: null
        });
      }
    } catch {
      // Keep prior operational counters cleanly
    }
  }, []);

  // 4. Incremental WebSocket updates updating ONLY affected sections
  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      if (msg.event_type === "heartbeat" || msg.event_type === "pong") {
        return;
      }

      // If we were previously showing demo/offline state and real WS traffic arrives, trigger REST sync
      if (isDemoRef.current) {
        void loadAll();
        return;
      }

      setBackendOnline(true);
      setOfflineError(null);
      setLastRefreshedAt(msg.timestamp);

      switch (msg.event_type) {
        case "driver_status_updated":
          setDrivers((prev) => {
            const existed = prev.data.items.some(
              (d) => d.driver_id === msg.data.driver_id
            );
            const nextItems = upsertDriverIfNewer(prev.data.items, msg.data);
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                items: nextItems,
                total: existed ? prev.data.total : prev.data.total + 1
              }
            };
          });
          break;

        case "device_connected":
        case "device_disconnected":
          setDevices((prev) => {
            const existed = prev.data.items.some(
              (d) => d.device_id === msg.data.device_id
            );
            const nextItems = upsertDeviceIfNewer(prev.data.items, msg.data);
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                items: nextItems,
                total: existed ? prev.data.total : prev.data.total + 1
              }
            };
          });
          break;

        case "session_started":
          setSessions((prev) => {
            const existedAny = prev.data.recentItems.some(
              (s) => s.session_id === msg.data.session_id
            );
            const existedActive = prev.data.recentItems.some(
              (s) =>
                s.session_id === msg.data.session_id && s.status === "ACTIVE"
            );
            const nextItems = upsertSessionIfNewer(
              prev.data.recentItems,
              msg.data
            );
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                recentItems: nextItems.slice(0, 20),
                activeTotal:
                  !existedActive && msg.data.status === "ACTIVE"
                    ? prev.data.activeTotal + 1
                    : prev.data.activeTotal,
                total: prev.data.total + (existedAny ? 0 : 1)
              }
            };
          });
          break;

        case "session_ended":
          setSessions((prev) => {
            const wasActive = prev.data.recentItems.some(
              (s) =>
                s.session_id === msg.data.session_id && s.status === "ACTIVE"
            );
            const nextItems = upsertSessionIfNewer(
              prev.data.recentItems,
              msg.data
            );
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                ...prev.data,
                recentItems: nextItems.slice(0, 20),
                activeTotal: wasActive
                  ? Math.max(0, prev.data.activeTotal - 1)
                  : prev.data.activeTotal
              }
            };
          });
          break;

        case "monitoring_event":
          setEvents((prev) => {
            const { items, isNew } = upsertMonitoringEventBounded(
              prev.data.items,
              msg.data
            );
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                items,
                total: isNew ? prev.data.total + 1 : prev.data.total
              }
            };
          });
          break;

        case "fatigue_alert_created":
        case "alert_acknowledged":
        case "alert_resolved":
          setAlerts((prev) => {
            const { items, isNew } = upsertAlertIfNewer(
              prev.data.items,
              msg.data
            );
            return {
              ...prev,
              loading: false,
              error: null,
              data: {
                items,
                total: isNew ? prev.data.total + 1 : prev.data.total
              }
            };
          });
          void refreshOperationalSummaries();
          break;

        case "shift_created":
        case "shift_updated":
        case "shift_started":
        case "shift_completed":
        case "driver_checked_in":
        case "driver_checked_out":
        case "driver_assignment_changed":
        case "dispatch_request_created":
        case "dispatch_recommendation_generated":
        case "dispatch_assignment_confirmed":
        case "dispatch_assignment_overridden":
          void refreshOperationalSummaries();
          break;
      }
    });
  }, [realtime, loadAll, refreshOperationalSummaries]);

  const driverLookup = useMemo(() => {
    const map: Record<string, DriverResponse> = {};
    for (const driver of drivers.data.items) {
      map[driver.driver_id] = driver;
    }
    return map;
  }, [drivers.data.items]);

  const kpis = useMemo(
    () =>
      computeOverviewKpis({
        drivers: drivers.data.items,
        driversTotal: drivers.data.total,
        devices: devices.data.items,
        devicesTotal: devices.data.total,
        activeSessionsTotal: sessions.data.activeTotal,
        alerts: alerts.data.items,
        alertsTotal: alerts.data.total
      }),
    [
      drivers.data.items,
      drivers.data.total,
      devices.data.items,
      devices.data.total,
      sessions.data.activeTotal,
      alerts.data.items,
      alerts.data.total
    ]
  );

  const chartSeries = useMemo(
    () =>
      aggregateMonitoringEventsChart(events.data.items, events.data.total),
    [events.data.items, events.data.total]
  );

  const activityFeed = useMemo(
    () =>
      buildRecentActivityFeed({
        events: events.data.items,
        alerts: alerts.data.items,
        sessions: sessions.data.recentItems,
        devices: devices.data.items,
        driverLookup,
        maxItems: 12
      }),
    [
      events.data.items,
      alerts.data.items,
      sessions.data.recentItems,
      devices.data.items,
      driverLookup
    ]
  );

  return {
    health,
    drivers,
    devices,
    sessions,
    alerts,
    events,
    shiftAnalytics,
    dispatchAnalytics,
    kpis,
    chartSeries,
    activityFeed,
    driverLookup,
    isDemo,
    backendOnline,
    offlineError,
    isRefreshing,
    lastRefreshedAt,
    wsConnectionState: realtime.connectionState,
    fallbackPollingActive,
    refreshNow: loadAll
  };
}
