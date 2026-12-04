import { Battery, Cpu } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";
import type { DeviceResponse, DriverResponse } from "../../types/api";
import { formatRelativeTime } from "../../utils/formatters";
import type { OverviewKpiSummary } from "../../utils/overviewAggregation";

interface DeviceHealthPanelProps {
  devices: DeviceResponse[];
  kpis: OverviewKpiSummary;
  driverLookup: Record<string, DriverResponse>;
  loading: boolean;
  error: string | null;
  isDemo: boolean;
  onRetry: () => void;
}

export function DeviceHealthPanel({
  devices,
  kpis,
  driverLookup,
  loading,
  error,
  isDemo,
  onRetry
}: DeviceHealthPanelProps) {
  return (
    <section className="panel-surface flex flex-col justify-between rounded-xl p-5">
      <div>
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Device Health & Connectivity
            </h2>
          </div>
          <div className="flex items-center gap-2">
            {isDemo && (
              <StatusBadge label="SIMULATED" tone="demo" showDot={false} mono />
            )}
            <Link
              to="/devices"
              className="text-xs font-medium text-blue-400 transition hover:text-cyan-300"
            >
              Inventory →
            </Link>
          </div>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-2">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Connected
            </p>
            <p className="mt-0.5 font-mono text-base font-semibold text-emerald-300 tabular-nums">
              {kpis.connectedDevices}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Reconnecting
            </p>
            <p className="mt-0.5 font-mono text-base font-semibold text-amber-300 tabular-nums">
              {kpis.reconnectingDevices}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Disconnected
            </p>
            <p className="mt-0.5 font-mono text-base font-semibold text-slate-300 tabular-nums">
              {kpis.disconnectedDevices}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2.5">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Error / Lead-Off
            </p>
            <p
              className={`mt-0.5 font-mono text-base font-semibold tabular-nums ${
                kpis.errorDevices + kpis.leadOffDevices > 0
                  ? "text-rose-300"
                  : "text-slate-300"
              }`}
            >
              {kpis.errorDevices} / {kpis.leadOffDevices}
            </p>
          </div>
        </div>

        {loading ? (
          <LoadingState rows={3} label="Checking device heartbeats..." />
        ) : error && !isDemo ? (
          <ErrorState
            title="Device Inventory Unavailable"
            message={error}
            onRetry={onRetry}
          />
        ) : devices.length === 0 ? (
          <EmptyState
            title="No Devices Registered"
            description="No monitoring devices are currently registered with the backend."
          />
        ) : (
          <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800/80 bg-slate-900/40">
            {devices.slice(0, 5).map((device) => {
              const driver = device.assigned_driver_id
                ? driverLookup[device.assigned_driver_id]
                : undefined;

              return (
                <div key={device.device_id} className="space-y-1.5 px-3 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate font-mono text-xs font-semibold text-slate-100">
                        {device.device_id}
                      </span>
                      <StatusBadge
                        label={device.is_simulated ? "SIMULATED" : "PHYSICAL"}
                        tone={device.is_simulated ? "demo" : "neutral"}
                        showDot={false}
                        mono
                      />
                    </div>
                    <StatusBadge label={device.connection_status} />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                    <span className="truncate">
                      Driver:{" "}
                      <span className="text-slate-300">
                        {driver
                          ? driver.full_name
                          : device.assigned_driver_id || "Unassigned"}
                      </span>
                    </span>

                    <div className="flex items-center gap-2 font-mono tabular-nums">
                      <span
                        className={
                          device.lead_off_active
                            ? "text-amber-300"
                            : "text-emerald-300"
                        }
                      >
                        {device.lead_off_active ? "LEAD OFF" : "ECG OK"}
                      </span>
                      <span className="inline-flex items-center gap-1 text-slate-300">
                        <Battery className="h-3 w-3 text-slate-400" />
                        {device.battery_percent !== null &&
                        device.battery_percent !== undefined
                          ? `${device.battery_percent.toFixed(0)}%`
                          : "—"}
                      </span>
                      <span className="text-slate-500">
                        {formatRelativeTime(device.last_seen)}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <p className="mt-3 text-[11px] text-slate-500">
        Note: Device disconnect or lead-off reflects hardware link state, not
        confirmed driver fatigue.
      </p>
    </section>
  );
}
