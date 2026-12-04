import {
  Activity,
  AlertTriangle,
  Cpu,
  Edit3,
  Link2,
  Phone,
  RefreshCw,
  Truck
} from "lucide-react";

import { useDriverProfile } from "../../hooks/useDriverProfile";
import type { DriverResponse } from "../../types/api";
import { formatRelativeTime, formatTimestampShort } from "../../utils/formatters";
import { DrawerPanel } from "../ModalDialog";
import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";

interface DriverProfileDrawerProps {
  driverId: string | null;
  onClose: () => void;
  onEditDriver: (driver: DriverResponse) => void;
  onAssignDeviceForDriver: (driver: DriverResponse) => void;
}

export function DriverProfileDrawer({
  driverId,
  onClose,
  onEditDriver,
  onAssignDeviceForDriver
}: DriverProfileDrawerProps) {
  const {
    driver,
    assignedDevices,
    sessions,
    events,
    openAlerts,
    loading,
    error,
    refetch
  } = useDriverProfile(driverId);

  return (
    <DrawerPanel
      open={driverId !== null}
      onClose={onClose}
      title={driver ? driver.full_name : "Driver Profile"}
      subtitle={
        driver
          ? `${driver.employee_code} · ${driver.driver_id}`
          : driverId || undefined
      }
    >
      {loading ? (
        <LoadingState rows={5} label="Loading driver profile..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load Driver Profile"
          message={error}
          onRetry={() => void refetch()}
        />
      ) : !driver ? (
        <EmptyState
          title="Driver Not Found"
          description="The requested driver record could not be loaded."
        />
      ) : (
        <div className="space-y-5">
          {/* Header Actions & Identity */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge label={driver.shift_status} />
                <StatusBadge label={driver.current_monitoring_state} mono />
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void refetch()}
                  className="rounded-lg border border-slate-700 bg-slate-900 p-1.5 text-slate-300 transition hover:text-white"
                  title="Refresh profile"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => onEditDriver(driver)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-500/15 px-3 py-1.5 text-xs font-medium text-blue-200 transition hover:bg-blue-500/25"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  <span>Edit Profile</span>
                </button>
              </div>
            </div>

            <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
              <div className="flex items-center gap-2 text-slate-300">
                <Truck className="h-3.5 w-3.5 text-slate-400" />
                <span>Vehicle: {driver.vehicle_id || "Unassigned"}</span>
              </div>
              <div className="flex items-center gap-2 text-slate-300">
                <Phone className="h-3.5 w-3.5 text-slate-400" />
                <span>Phone: {driver.phone || "Not provided"}</span>
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                Created: {formatTimestampShort(driver.created_at)}
              </div>
              <div className="font-mono text-[11px] text-slate-400">
                Updated: {formatTimestampShort(driver.updated_at)}
              </div>
            </dl>
          </div>

          {/* Assigned Devices */}
          <section>
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <Cpu className="h-3.5 w-3.5 text-cyan-400" />
                <span>Assigned Devices ({assignedDevices.length})</span>
              </h3>
              <button
                type="button"
                onClick={() => onAssignDeviceForDriver(driver)}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-400 transition hover:text-cyan-300"
              >
                <Link2 className="h-3.5 w-3.5" />
                <span>Manage Assignment</span>
              </button>
            </div>

            {assignedDevices.length === 0 ? (
              <p className="rounded-lg border border-slate-800 bg-slate-900/40 px-3.5 py-3 text-xs text-slate-400">
                No monitoring device is currently assigned to this driver.
              </p>
            ) : (
              <div className="space-y-2">
                {assignedDevices.map((dev) => (
                  <div
                    key={dev.device_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/50 px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold text-slate-100">
                          {dev.device_id}
                        </span>
                        <StatusBadge
                          label={dev.is_simulated ? "SIMULATED" : "PHYSICAL"}
                          tone={dev.is_simulated ? "demo" : "neutral"}
                          showDot={false}
                          mono
                        />
                      </div>
                      <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                        {dev.device_type} · Seen{" "}
                        {formatRelativeTime(dev.last_seen)}
                      </p>
                    </div>
                    <StatusBadge label={dev.connection_status} />
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Open Alerts */}
          <section>
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
              <span>Open Alerts ({openAlerts.length})</span>
            </h3>
            {openAlerts.length === 0 ? (
              <p className="rounded-lg border border-slate-800 bg-slate-900/40 px-3.5 py-3 text-xs text-slate-400">
                No unresolved alerts linked to this driver.
              </p>
            ) : (
              <div className="space-y-2">
                {openAlerts.map((alert) => (
                  <div
                    key={alert.alert_id}
                    className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge label={alert.level} mono />
                        <StatusBadge label={alert.acknowledgement_status} />
                      </div>
                      <span className="font-mono text-[11px] text-slate-400">
                        {formatTimestampShort(alert.created_at)}
                      </span>
                    </div>
                    <p className="mt-1.5 text-slate-200">{alert.reason}</p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Session History */}
          <section>
            <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Monitoring Session History ({sessions.length})
            </h3>
            {sessions.length === 0 ? (
              <p className="rounded-lg border border-slate-800 bg-slate-900/40 px-3.5 py-3 text-xs text-slate-400">
                No monitoring sessions recorded for this driver yet.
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
                        Start: {formatTimestampShort(sess.started_at)}
                        {sess.ended_at
                          ? ` · End: ${formatTimestampShort(sess.ended_at)}`
                          : ""}
                      </p>
                    </div>
                    <StatusBadge label={sess.status} />
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Latest Monitoring Events */}
          <section>
            <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <Activity className="h-3.5 w-3.5 text-cyan-400" />
              <span>Latest Monitoring Events ({events.length})</span>
            </h3>
            {events.length === 0 ? (
              <p className="rounded-lg border border-slate-800 bg-slate-900/40 px-3.5 py-3 text-xs text-slate-400">
                No monitoring events recorded for this driver.
              </p>
            ) : (
              <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-900/40">
                {events.slice(0, 5).map((ev) => (
                  <div key={ev.event_id} className="px-3.5 py-2.5 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <StatusBadge label={ev.decision_state} mono />
                      <span className="font-mono text-[11px] text-slate-400">
                        {formatTimestampShort(ev.timestamp)}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-300">
                      {ev.explanation || "Monitoring window recorded"}
                    </p>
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
