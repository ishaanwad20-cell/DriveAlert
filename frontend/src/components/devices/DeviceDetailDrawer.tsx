import {
  Activity,
  Battery,
  HeartPulse,
  Link2,
  RefreshCw
} from "lucide-react";

import { useDeviceDetail } from "../../hooks/useDeviceDetail";
import type { DeviceResponse, DriverResponse } from "../../types/api";
import { formatRelativeTime, formatTimestampShort } from "../../utils/formatters";
import { DrawerPanel } from "../ModalDialog";
import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";

interface DeviceDetailDrawerProps {
  deviceId: string | null;
  driverLookup: Record<string, DriverResponse>;
  onClose: () => void;
  onOpenAssignModal: (device: DeviceResponse) => void;
}

export function DeviceDetailDrawer({
  deviceId,
  driverLookup,
  onClose,
  onOpenAssignModal
}: DeviceDetailDrawerProps) {
  const { device, sessions, recentEvents, loading, error, refetch } =
    useDeviceDetail(deviceId);

  const assignedDriver = device?.assigned_driver_id
    ? driverLookup[device.assigned_driver_id]
    : undefined;
  const latestSignal = recentEvents[0]?.signal_quality ?? null;

  return (
    <DrawerPanel
      open={deviceId !== null}
      onClose={onClose}
      title={device ? device.device_id : "Device Details"}
      subtitle={
        device
          ? `${device.device_type} · fw ${device.firmware_version} · ${device.transport}`
          : deviceId || undefined
      }
    >
      {loading ? (
        <LoadingState rows={5} label="Loading device telemetry summary..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load Device Details"
          message={error}
          onRetry={() => void refetch()}
        />
      ) : !device ? (
        <EmptyState
          title="Device Not Found"
          description="The requested monitoring device record could not be loaded."
        />
      ) : (
        <div className="space-y-5">
          {/* Identity & Connectivity */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge label={device.connection_status} />
                <StatusBadge
                  label={device.is_simulated ? "SIMULATED" : "PHYSICAL"}
                  tone={device.is_simulated ? "demo" : "neutral"}
                  showDot={false}
                  mono
                />
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void refetch()}
                  className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-300 transition hover:text-white"
                  title="Refresh device"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => onOpenAssignModal(device)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-500/15 px-3 py-1.5 text-xs font-medium text-blue-200 transition hover:bg-blue-500/25"
                >
                  <Link2 className="h-3.5 w-3.5" />
                  <span>Assign Driver</span>
                </button>
              </div>
            </div>

            <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-slate-400">Assigned Driver</dt>
                <dd className="mt-0.5 font-medium text-slate-100">
                  {assignedDriver
                    ? `${assignedDriver.full_name} (${assignedDriver.employee_code})`
                    : device.assigned_driver_id || "Unassigned"}
                </dd>
              </div>
              <div>
                <dt className="text-slate-400">Last Communication</dt>
                <dd className="mt-0.5 font-mono text-slate-200">
                  {formatTimestampShort(device.last_seen)} (
                  {formatRelativeTime(device.last_seen)})
                </dd>
              </div>
            </dl>
          </div>

          {/* Hardware & ECG Health */}
          <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <h3 className="mb-3 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <HeartPulse className="h-3.5 w-3.5 text-cyan-400" />
              <span>Hardware & ECG Signal-Quality Summary</span>
            </h3>

            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <p className="text-slate-400">ECG Lead-Off Status</p>
                <div className="mt-1.5">
                  <StatusBadge
                    label={device.lead_off_active ? "LEAD OFF" : "ECG LINK OK"}
                    tone={device.lead_off_active ? "warning" : "success"}
                    mono
                  />
                </div>
              </div>

              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <p className="flex items-center gap-1 text-slate-400">
                  <Battery className="h-3.5 w-3.5" />
                  <span>Battery Telemetry</span>
                </p>
                <p className="mt-1.5 font-mono text-sm font-semibold text-slate-100 tabular-nums">
                  {device.battery_percent !== null
                    ? `${device.battery_percent.toFixed(0)}%`
                    : "Not reported"}
                  {device.battery_voltage !== null
                    ? ` (${device.battery_voltage.toFixed(2)} V)`
                    : ""}
                </p>
              </div>
            </div>

            {latestSignal ? (
              <div className="mt-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3 font-mono text-[11px] text-slate-300">
                <p className="mb-1.5 text-slate-400">
                  Latest event signal_quality ({recentEvents[0].event_id}):
                </p>
                <div className="grid gap-1 sm:grid-cols-2">
                  <span>
                    ecg_status: {String(latestSignal.ecg_status ?? "—")}
                  </span>
                  <span>
                    ecg_usable: {String(latestSignal.ecg_usable ?? "—")}
                  </span>
                  <span>
                    valid_rr_count: {String(latestSignal.valid_rr_count ?? "—")}
                  </span>
                  <span>
                    ecg_flatline: {String(latestSignal.ecg_flatline ?? "—")}
                  </span>
                </div>
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-400">
                No monitoring event signal-quality records reported by this unit
                yet.
              </p>
            )}
          </section>

          {/* Related Monitoring Sessions */}
          <section>
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <Activity className="h-3.5 w-3.5 text-cyan-400" />
              <span>Related Monitoring Sessions ({sessions.length})</span>
            </h3>
            {sessions.length === 0 ? (
              <p className="rounded-lg border border-slate-800 bg-slate-900/40 px-3.5 py-3 text-xs text-slate-400">
                No monitoring sessions associated with this device.
              </p>
            ) : (
              <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-900/40">
                {sessions.map((sess) => (
                  <div
                    key={sess.session_id}
                    className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-mono text-slate-200">
                        {sess.session_id}
                      </p>
                      <p className="font-mono text-[11px] text-slate-400">
                        Driver: {sess.driver_id || "—"} · Started{" "}
                        {formatTimestampShort(sess.started_at)}
                      </p>
                    </div>
                    <StatusBadge label={sess.status} />
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </DrawerPanel>
  );
}
