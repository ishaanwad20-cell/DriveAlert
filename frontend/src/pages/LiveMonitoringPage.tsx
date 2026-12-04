import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, Cpu, RefreshCw } from "lucide-react";

import { PageHeader } from "../components/PageHeader";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { useFleetRealtime } from "../hooks/useFleetRealtime";
import { BackendApiError } from "../services/apiClient";
import { listDevices } from "../services/devicesService";
import { listDrivers } from "../services/driversService";
import { listMonitoringEvents } from "../services/monitoringService";
import { listSessions } from "../services/sessionsService";
import type {
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api";
import { formatRelativeTime, formatTimestampShort } from "../utils/formatters";
import {
  upsertDeviceIfNewer,
  upsertMonitoringEventBounded,
  upsertSessionIfNewer
} from "../utils/realtimeReducers";

const FALLBACK_POLL_INTERVAL_MS = 30_000;

export function LiveMonitoringPage() {
  const realtime = useFleetRealtime();

  const [sessions, setSessions] = useState<SessionResponse[]>([]);
  const [devices, setDevices] = useState<DeviceResponse[]>([]);
  const [events, setEvents] = useState<MonitoringEventResponse[]>([]);
  const [driverLookup, setDriverLookup] = useState<
    Record<string, DriverResponse>
  >({});
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const inFlightRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);

  const loadSnapshot = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setRefreshing(true);

    try {
      const [sessRes, devRes, evRes, drvRes] = await Promise.all([
        listSessions({ status: "ACTIVE", limit: 50, offset: 0 }),
        listDevices({ limit: 100, offset: 0 }),
        listMonitoringEvents({ limit: 50, offset: 0 }),
        listDrivers({ limit: 200, offset: 0 }).catch(() => null)
      ]);
      if (!mountedRef.current) return;

      setSessions(sessRes.items);
      setDevices(devRes.items);
      setEvents(evRes.items);

      if (drvRes) {
        const map: Record<string, DriverResponse> = {};
        for (const drv of drvRes.items) {
          map[drv.driver_id] = drv;
        }
        setDriverLookup(map);
      }

      setError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      const apiErr = err as BackendApiError;
      setError(apiErr?.message || "Failed to load live monitoring feed");
    } finally {
      inFlightRef.current = false;
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, []);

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
    if (!fallbackPollingActive) return undefined;
    const timer = window.setInterval(() => {
      void loadSnapshot();
    }, FALLBACK_POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [fallbackPollingActive, loadSnapshot]);

  useEffect(() => {
    return realtime.subscribeMessages((msg) => {
      if (msg.event_type === "session_started") {
        setSessions((prev) => upsertSessionIfNewer(prev, msg.data));
      } else if (msg.event_type === "session_ended") {
        setSessions((prev) =>
          prev.filter((s) => s.session_id !== msg.data.session_id)
        );
      } else if (msg.event_type === "monitoring_event") {
        setEvents(
          (prev) => upsertMonitoringEventBounded(prev, msg.data).items
        );
      } else if (
        msg.event_type === "device_connected" ||
        msg.event_type === "device_disconnected"
      ) {
        setDevices((prev) => upsertDeviceIfNewer(prev, msg.data));
      }
    });
  }, [realtime]);

  return (
    <div>
      <PageHeader
        title="Live Monitoring"
        description="Real-time WebSocket stream of active monitoring sessions, telemetry decision windows, and connected device state."
        sourceLabel={error ? undefined : "LIVE API"}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <StatusBadge
              label={
                realtime.connectionState === "CONNECTED"
                  ? "WS STREAM LIVE"
                  : `WS ${realtime.connectionState}`
              }
              tone={
                realtime.connectionState === "CONNECTED" ? "success" : "warning"
              }
              mono
            />

            <button
              type="button"
              onClick={() => void loadSnapshot()}
              disabled={refreshing}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              />
              <span>Refresh</span>
            </button>
          </div>
        }
      />

      {loading ? (
        <LoadingState rows={5} label="Connecting to live fleet stream..." />
      ) : error ? (
        <ErrorState
          title="Live Monitoring Feed Unavailable"
          message={error}
          onRetry={() => void loadSnapshot()}
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Active Sessions & Device Link Summary */}
          <section className="panel-surface rounded-xl p-5 lg:col-span-5">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-cyan-400" />
                <h2 className="text-sm font-semibold text-slate-100">
                  Active Monitoring Sessions ({sessions.length})
                </h2>
              </div>
            </div>

            {sessions.length === 0 ? (
              <EmptyState
                title="No Active Monitoring Sessions"
                description="Sessions started via /api/sessions/start appear here automatically via /ws/fleet."
              />
            ) : (
              <div className="space-y-2.5">
                {sessions.map((sess) => {
                  const drv = sess.driver_id
                    ? driverLookup[sess.driver_id]
                    : undefined;
                  const dev = sess.device_id
                    ? devices.find((d) => d.device_id === sess.device_id)
                    : undefined;

                  return (
                    <div
                      key={sess.session_id}
                      className="rounded-lg border border-slate-800 bg-slate-900/50 p-3.5 text-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-semibold text-slate-100">
                          {sess.session_id}
                        </span>
                        <StatusBadge label={sess.status} />
                      </div>
                      <p className="mt-1.5 text-slate-300">
                        Driver:{" "}
                        {drv
                          ? `${drv.full_name} (${drv.employee_code})`
                          : sess.driver_id || "Unassigned"}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
                        <span>
                          Device: {sess.device_id || "—"}{" "}
                          {dev ? `(${dev.connection_status})` : ""}
                        </span>
                        <span>Started {formatRelativeTime(sess.started_at)}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Live Telemetry Windows */}
          <section className="panel-surface rounded-xl p-5 lg:col-span-7">
            <div className="mb-4 flex items-center gap-2">
              <Activity className="h-4 w-4 text-cyan-400" />
              <h2 className="text-sm font-semibold text-slate-100">
                Real-Time Decision Windows ({events.length})
              </h2>
            </div>

            {events.length === 0 ? (
              <EmptyState
                title="No Telemetry Windows Received"
                description="Monitoring window events pushed through /api/monitoring/events will stream here live."
              />
            ) : (
              <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-900/40">
                {events.slice(0, 30).map((ev) => (
                  <div key={ev.event_id} className="px-4 py-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge label={ev.decision_state} mono />
                        <StatusBadge label={ev.alert_level} mono />
                      </div>
                      <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                        {formatTimestampShort(ev.timestamp)}
                      </span>
                    </div>
                    <p className="mt-1.5 text-slate-200">
                      {ev.explanation || "Window processed"}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-slate-500">
                      Session: {ev.session_id} · Device: {ev.device_id || "—"} ·
                      Modalities: {ev.contributing_modalities.join(" + ") || "—"}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
