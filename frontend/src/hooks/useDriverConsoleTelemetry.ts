import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useFleetRealtime } from "../hooks/useFleetRealtime";
import { listAlerts } from "../services/alertsService";
import { BackendApiError } from "../services/apiClient";
import { listDevices } from "../services/devicesService";
import { listDrivers } from "../services/driversService";
import {
  fetchBackendHealth,
  listMonitoringEvents
} from "../services/monitoringService";
import { listSessions } from "../services/sessionsService";
import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api";
import {
  buildDriverAlertGuidance,
  deriveAiMonitoringStatus,
  deriveEcgSensorStatus,
  deriveFaceDetectionStatus,
  deriveOverallMonitoringMode
} from "../utils/driverConsoleStatus";
import type {
  LocalBridgeConnectionState,
  LocalBridgeDerivedStatus
} from "../services/localBridgeClient";
import type { CameraPreviewStatus } from "../utils/cameraController";
import {
  doesMessageMatchDriverContext,
  parseTimestampMs
} from "../utils/realtimeReducers";

const FALLBACK_POLL_INTERVAL_MS = 30_000;
const STALE_TELEMETRY_AGE_MS = 60_000;

export function useDriverConsoleTelemetry(bridgeInputs?: {
  cameraStatus?: CameraPreviewStatus;
  bridgeState?: LocalBridgeConnectionState;
  bridgeStatus?: LocalBridgeDerivedStatus | null;
}) {
  const cameraStatus = bridgeInputs?.cameraStatus ?? "STOPPED";
  const bridgeState = bridgeInputs?.bridgeState ?? "NOT CONNECTED";
  const bridgeStatus = bridgeInputs?.bridgeStatus ?? null;
  const realtime = useFleetRealtime();

  const [drivers, setDrivers] = useState<DriverResponse[]>([]);
  const [selectedDriverId, setSelectedDriverIdState] = useState<string>("");
  const [activeSession, setActiveSession] = useState<SessionResponse | null>(
    null
  );
  const [device, setDevice] = useState<DeviceResponse | null>(null);
  const [latestEvent, setLatestEvent] =
    useState<MonitoringEventResponse | null>(null);
  const [latestAlert, setLatestAlert] = useState<AlertResponse | null>(null);

  const [backendOnline, setBackendOnline] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [lastRefreshedIso, setLastRefreshedIso] = useState<string | null>(null);

  const inFlightRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const contextRef = useRef<{
    driverId: string;
    sessionId: string | null;
    deviceId: string | null;
  }>({ driverId: "", sessionId: null, deviceId: null });

  useEffect(() => {
    contextRef.current = {
      driverId: selectedDriverId,
      sessionId: activeSession?.session_id ?? null,
      deviceId: device?.device_id ?? null
    };
  }, [selectedDriverId, activeSession?.session_id, device?.device_id]);

  // Clear previous driver's state immediately on switch so stale records never leak
  const setSelectedDriverId = useCallback((nextId: string) => {
    setSelectedDriverIdState(nextId);
    setActiveSession(null);
    setDevice(null);
    setLatestEvent(null);
    setLatestAlert(null);
  }, []);

  const refresh = useCallback(async () => {
    if (inFlightRef.current) {
      return;
    }
    inFlightRef.current = true;
    setRefreshing(true);
    const requestedDriverId = selectedDriverId;

    try {
      await fetchBackendHealth();
      const driversRes = await listDrivers({ limit: 100, offset: 0 });
      if (!mountedRef.current) {
        return;
      }

      setBackendOnline(true);
      setErrorMessage(null);
      setDrivers(driversRes.items);

      const resolvedDriverId = driversRes.items.some(
        (d) => d.driver_id === requestedDriverId
      )
        ? requestedDriverId
        : "";

      if (!resolvedDriverId) {
        setActiveSession(null);
        setDevice(null);
        setLatestEvent(null);
        setLatestAlert(null);
        setLastRefreshedIso(new Date().toISOString());
        return;
      }

      const [sessionsRes, devicesRes, eventsRes, alertsRes] =
        await Promise.allSettled([
          listSessions({
            driver_id: resolvedDriverId,
            status: "ACTIVE",
            limit: 5,
            offset: 0
          }),
          listDevices({ limit: 200, offset: 0 }),
          listMonitoringEvents({
            driver_id: resolvedDriverId,
            limit: 1,
            offset: 0
          }),
          listAlerts({
            driver_id: resolvedDriverId,
            limit: 5,
            offset: 0
          })
        ]);

      if (!mountedRef.current || contextRef.current.driverId !== resolvedDriverId) {
        return;
      }

      const currentSession =
        sessionsRes.status === "fulfilled" && sessionsRes.value.items.length > 0
          ? sessionsRes.value.items[0]
          : null;
      setActiveSession(currentSession);

      let matchedDevice: DeviceResponse | null = null;
      if (devicesRes.status === "fulfilled") {
        const allDevices = devicesRes.value.items;
        if (currentSession?.device_id) {
          matchedDevice =
            allDevices.find((d) => d.device_id === currentSession.device_id) ??
            null;
        }
        if (!matchedDevice) {
          matchedDevice =
            allDevices.find((d) => d.assigned_driver_id === resolvedDriverId) ??
            null;
        }
      }
      setDevice(matchedDevice);

      setLatestEvent(
        eventsRes.status === "fulfilled" && eventsRes.value.items.length > 0
          ? eventsRes.value.items[0]
          : null
      );

      if (alertsRes.status === "fulfilled" && alertsRes.value.items.length > 0) {
        const openFirst =
          alertsRes.value.items.find(
            (a) => a.acknowledgement_status !== "RESOLVED"
          ) ?? alertsRes.value.items[0];
        setLatestAlert(openFirst);
      } else {
        setLatestAlert(null);
      }

      setLastRefreshedIso(new Date().toISOString());
    } catch (err) {
      if (!mountedRef.current) {
        return;
      }
      const msg =
        err instanceof BackendApiError
          ? err.message
          : "Unable to query backend monitoring telemetry";
      setBackendOnline(false);
      setErrorMessage(msg);
      setDrivers([]);
      setActiveSession(null);
      setDevice(null);
      setLatestEvent(null);
      setLatestAlert(null);
      setLastRefreshedIso(new Date().toISOString());
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [selectedDriverId]);

  // 1. Initial & per-driver REST load
  useEffect(() => {
    mountedRef.current = true;
    void refresh();
    return () => {
      mountedRef.current = false;
    };
  }, [refresh]);

  // 2. Reconcile REST snapshot on WebSocket reconnect
  useEffect(() => {
    if (realtime.reconnectSeq > 0) {
      void refresh();
    }
  }, [realtime.reconnectSeq, refresh]);

  // 3. Fallback polling ONLY while WebSocket is disconnected
  const fallbackPollingActive = realtime.connectionState !== "CONNECTED";
  useEffect(() => {
    if (!fallbackPollingActive) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      void refresh();
    }, FALLBACK_POLL_INTERVAL_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [fallbackPollingActive, refresh]);

  // 4. Filter live WebSocket telemetry strictly to selected driver/session/device
  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      if (msg.event_type === "heartbeat" || msg.event_type === "pong") {
        return;
      }

      const { driverId, sessionId, deviceId } = contextRef.current;

      // Update driver selector options live if a new driver is created/updated
      if (msg.event_type === "driver_status_updated") {
        setDrivers((prev) => {
          const exists = prev.some((d) => d.driver_id === msg.data.driver_id);
          if (!exists) return [msg.data, ...prev];
          return prev.map((d) =>
            d.driver_id === msg.data.driver_id ? msg.data : d
          );
        });
      }

      if (
        !doesMessageMatchDriverContext({
          selectedDriverId: driverId,
          activeSessionId: sessionId,
          linkedDeviceId: deviceId,
          eventType: msg.event_type,
          data: msg.data as unknown as Record<string, unknown>
        })
      ) {
        return;
      }

      setBackendOnline(true);
      setLastRefreshedIso(msg.timestamp);

      switch (msg.event_type) {
        case "device_connected":
        case "device_disconnected":
          setDevice((prev) => {
            if (
              prev &&
              parseTimestampMs(msg.data.updated_at) <
                parseTimestampMs(prev.updated_at)
            ) {
              return prev;
            }
            return msg.data;
          });
          break;

        case "session_started":
          setActiveSession(msg.data);
          break;

        case "session_ended":
          setActiveSession((prev) =>
            prev && prev.session_id === msg.data.session_id ? null : prev
          );
          break;

        case "monitoring_event":
          setLatestEvent((prev) => {
            if (
              prev &&
              parseTimestampMs(msg.data.timestamp) <
                parseTimestampMs(prev.timestamp)
            ) {
              return prev;
            }
            return msg.data;
          });
          break;

        case "fatigue_alert_created":
        case "alert_acknowledged":
        case "alert_resolved":
          setLatestAlert((prev) => {
            if (
              prev &&
              prev.alert_id === msg.data.alert_id &&
              parseTimestampMs(msg.data.updated_at) <
                parseTimestampMs(prev.updated_at)
            ) {
              return prev;
            }
            return msg.data;
          });
          break;
      }
    });
  }, [realtime]);

  const selectedDriver = useMemo(
    () => drivers.find((d) => d.driver_id === selectedDriverId) ?? null,
    [drivers, selectedDriverId]
  );

  const telemetryIsStale = useMemo(() => {
    if (!activeSession || !latestEvent) return false;
    const evMs = parseTimestampMs(latestEvent.timestamp);
    return evMs > 0 && Date.now() - evMs > STALE_TELEMETRY_AGE_MS;
  }, [activeSession, latestEvent]);

  const aiMonitoring = useMemo(() => {
    const base = deriveAiMonitoringStatus({
      backendOnline,
      hasSelectedDriver: selectedDriver !== null,
      activeSession,
      device,
      latestEvent,
      bridgeState,
      bridgeStatus
    });
    if (
      bridgeState !== "CONNECTED" &&
      telemetryIsStale &&
      base.isActivePipeline
    ) {
      return {
        ...base,
        status: "UNKNOWN" as const,
        detail: `Latest telemetry event is older than 60s (last seen ${latestEvent?.timestamp}). Waiting for fresh pipeline window.`,
        isActivePipeline: false
      };
    }
    return base;
  }, [
    backendOnline,
    selectedDriver,
    activeSession,
    device,
    latestEvent,
    telemetryIsStale,
    bridgeState,
    bridgeStatus
  ]);

  const faceDetection = useMemo(
    () =>
      deriveFaceDetectionStatus({
        backendOnline,
        activeSession,
        latestEvent: telemetryIsStale ? null : latestEvent,
        bridgeState,
        bridgeStatus
      }),
    [
      backendOnline,
      activeSession,
      latestEvent,
      telemetryIsStale,
      bridgeState,
      bridgeStatus
    ]
  );

  const ecgSensor = useMemo(
    () =>
      deriveEcgSensorStatus({
        backendOnline,
        device,
        latestEvent: telemetryIsStale ? null : latestEvent,
        bridgeState,
        bridgeStatus
      }),
    [
      backendOnline,
      device,
      latestEvent,
      telemetryIsStale,
      bridgeState,
      bridgeStatus
    ]
  );

  const monitoringMode = useMemo(
    () =>
      deriveOverallMonitoringMode({
        cameraStatus,
        bridgeState,
        bridgeStatus,
        aiMonitoring,
        ecgSensor
      }),
    [cameraStatus, bridgeState, bridgeStatus, aiMonitoring, ecgSensor]
  );

  const alertGuidance = useMemo(
    () =>
      buildDriverAlertGuidance({
        backendOnline,
        latestAlert,
        latestEvent
      }),
    [backendOnline, latestAlert, latestEvent]
  );

  return {
    drivers,
    selectedDriverId,
    setSelectedDriverId,
    selectedDriver,
    activeSession,
    device,
    latestEvent,
    latestAlert,
    backendOnline,
    wsConnectionState: realtime.connectionState,
    telemetryIsStale,
    loading,
    refreshing,
    errorMessage,
    lastRefreshedIso,
    aiMonitoring,
    faceDetection,
    ecgSensor,
    monitoringMode,
    alertGuidance,
    refresh
  };
}
