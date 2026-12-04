import {
  Activity,
  AlertTriangle,
  Calendar,
  CalendarClock,
  ClipboardList,
  Coffee,
  Cpu,
  Info,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  Users
} from "lucide-react";

import { MetricCard } from "../components/MetricCard";
import { PageHeader } from "../components/PageHeader";
import {
  DemoNoticeBanner,
  ErrorState
} from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { DeviceHealthPanel } from "../components/overview/DeviceHealthPanel";
import { FatigueAlertSummaryPanel } from "../components/overview/FatigueAlertSummaryPanel";
import { FleetActivityChart } from "../components/overview/FleetActivityChart";
import { RecentActivityPanel } from "../components/overview/RecentActivityPanel";
import { useOverviewSnapshot } from "../hooks/useOverviewSnapshot";
import { formatTimestampShort } from "../utils/formatters";

export function OverviewPage() {
  const {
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
    wsConnectionState,
    fallbackPollingActive,
    refreshNow
  } = useOverviewSnapshot();

  const currentDateLabel = new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "2-digit"
  }).format(new Date());

  const connectivityLabel = backendOnline
    ? "API ONLINE"
    : isDemo
      ? "DEMO FALLBACK"
      : "API OFFLINE";
  const connectivityTone = backendOnline
    ? "success"
    : isDemo
      ? "demo"
      : "danger";

  return (
    <div>
      <PageHeader
        title="Fleet Overview"
        description="Operational summary across registered drivers, device link health, active monitoring sessions, and fatigue alert triage."
        sourceLabel={isDemo ? "DEMO DATA" : backendOnline ? "LIVE API" : undefined}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/60 px-2.5 py-1.5 font-mono text-xs text-slate-300">
              <Calendar className="h-3.5 w-3.5 text-slate-400" />
              <span>{currentDateLabel}</span>
            </div>

            <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900/60 px-2.5 py-1.5 font-mono text-xs text-slate-400 tabular-nums">
              <Radio
                className={`h-3.5 w-3.5 ${
                  backendOnline
                    ? "text-emerald-400"
                    : isDemo
                      ? "text-cyan-400"
                      : "text-rose-400"
                }`}
              />
              <span>
                Refreshed: {formatTimestampShort(lastRefreshedAt)}
              </span>
            </div>

            <StatusBadge
              label={connectivityLabel}
              tone={connectivityTone}
              mono
            />

            <StatusBadge
              label={
                wsConnectionState === "CONNECTED"
                  ? "WS STREAM LIVE"
                  : fallbackPollingActive
                    ? "FALLBACK 30s"
                    : wsConnectionState
              }
              tone={
                wsConnectionState === "CONNECTED"
                  ? "success"
                  : "warning"
              }
              mono
            />

            <button
              type="button"
              onClick={() => void refreshNow()}
              disabled={isRefreshing}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
              />
              <span>Refresh</span>
            </button>
          </div>
        }
      />

      {isDemo && (
        <DemoNoticeBanner
          backendError={offlineError}
          onRetry={() => void refreshNow()}
        />
      )}

      {!backendOnline && !isDemo && offlineError && (
        <div className="mb-5">
          <ErrorState
            title="Backend Unavailable (Demo Fallback Disabled)"
            message={offlineError}
            onRetry={() => void refreshNow()}
          />
        </div>
      )}

      {/* KPI Metric Cards */}
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          title="Registered Drivers"
          value={
            drivers.error && !isDemo ? "ERR" : kpis.registeredDriversTotal
          }
          subtitle={
            drivers.error && !isDemo
              ? drivers.error
              : `${kpis.driversOnDutyOrDriving} on duty / driving (${kpis.driversDriving} driving)`
          }
          secondaryMeta={
            drivers.data.total > drivers.data.items.length
              ? `Status breakdown from latest ${drivers.data.items.length} of ${drivers.data.total}`
              : "Operational shift roster"
          }
          icon={Users}
          accent="blue"
          isDemo={isDemo}
          loading={drivers.loading}
          to="/drivers"
        />

        <MetricCard
          title="Registered Devices"
          value={
            devices.error && !isDemo ? "ERR" : kpis.registeredDevicesTotal
          }
          subtitle={
            devices.error && !isDemo
              ? devices.error
              : `${kpis.connectedDevices} connected · ${kpis.reconnectingDevices} reconnecting`
          }
          secondaryMeta={
            devices.error && !isDemo
              ? undefined
              : `${kpis.simulatedDevices} simulated · ${kpis.physicalDevices} physical`
          }
          icon={Cpu}
          accent="cyan"
          isDemo={isDemo}
          loading={devices.loading}
          to="/devices"
        />

        <MetricCard
          title="Active Monitoring Sessions"
          value={
            sessions.error && !isDemo ? "ERR" : kpis.activeSessionsTotal
          }
          subtitle={
            sessions.error && !isDemo
              ? sessions.error
              : `${sessions.data.total} recent session record(s) fetched`
          }
          secondaryMeta={
            health.data
              ? `DB ${health.data.database_status} · ${health.data.websocket_clients} WS subscriber(s)`
              : "WS live / 30s fallback"
          }
          icon={Activity}
          accent="emerald"
          isDemo={isDemo}
          loading={sessions.loading}
        />

        <MetricCard
          title="Open Fatigue Alerts"
          value={alerts.error && !isDemo ? "ERR" : kpis.openAlertsCount}
          subtitle={
            alerts.error && !isDemo
              ? alerts.error
              : `${kpis.unacknowledgedAlertsCount} unacknowledged · ${kpis.acknowledgedAlertsCount} acknowledged`
          }
          secondaryMeta={
            alerts.error && !isDemo
              ? undefined
              : `${kpis.alertsTotal} total logged alert(s)`
          }
          icon={AlertTriangle}
          accent={kpis.unacknowledgedAlertsCount > 0 ? "rose" : "amber"}
          isDemo={isDemo}
          loading={alerts.loading}
          to="/events"
        />
      </section>

      {/* Module 11 Shift & Dispatch Operations KPI Row */}
      <section className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <MetricCard
          title="Active Shifts"
          value={
            isDemo
              ? "N/A"
              : (shiftAnalytics.data?.active_count ?? 0)
          }
          subtitle={
            isDemo
              ? "Demo fallback mode"
              : `${shiftAnalytics.data?.scheduled_count ?? 0} scheduled · ${shiftAnalytics.data?.coverage_pct ?? 0}% coverage`
          }
          icon={CalendarClock}
          accent="emerald"
          isDemo={isDemo}
          loading={shiftAnalytics.loading}
          to="/shifts"
        />

        <MetricCard
          title="Scheduled Drivers"
          value={
            isDemo
              ? "N/A"
              : (shiftAnalytics.data?.total_assigned_slots ?? 0)
          }
          subtitle={
            isDemo
              ? "Demo fallback mode"
              : `${shiftAnalytics.data?.checked_in_active_count ?? 0} checked in · ${shiftAnalytics.data?.missed_check_in_count ?? 0} missed`
          }
          icon={Users}
          accent="blue"
          isDemo={isDemo}
          loading={shiftAnalytics.loading}
          to="/shifts"
        />

        <MetricCard
          title="Available Drivers"
          value={
            isDemo
              ? "N/A"
              : (dispatchAnalytics.data?.available_drivers_count ?? 0)
          }
          subtitle={
            isDemo
              ? "Demo fallback mode"
              : "Eligible under prototype rest/duty policy"
          }
          icon={UserCheck}
          accent="cyan"
          isDemo={isDemo}
          loading={dispatchAnalytics.loading}
          to="/dispatch"
        />

        <MetricCard
          title="Drivers on Break"
          value={
            isDemo
              ? "N/A"
              : (shiftAnalytics.data?.drivers_on_break_count ?? 0)
          }
          subtitle="Active break windows or BREAK duty"
          icon={Coffee}
          accent="amber"
          isDemo={isDemo}
          loading={shiftAnalytics.loading}
          to="/shifts"
        />

        <MetricCard
          title="Unassigned Dispatch"
          value={
            isDemo
              ? "N/A"
              : (dispatchAnalytics.data?.open_requests_count ?? 0)
          }
          subtitle={
            isDemo
              ? "Demo fallback mode"
              : `${dispatchAnalytics.data?.assigned_requests_count ?? 0} active assigned`
          }
          icon={ClipboardList}
          accent={
            (dispatchAnalytics.data?.open_requests_count ?? 0) > 0
              ? "amber"
              : "blue"
          }
          isDemo={isDemo}
          loading={dispatchAnalytics.loading}
          to="/dispatch"
        />

        <MetricCard
          title="Pending Safety Reviews"
          value={
            isDemo
              ? "N/A"
              : (dispatchAnalytics.data?.pending_safety_reviews_count ?? 0)
          }
          subtitle="Require manager review before dispatch"
          icon={ShieldAlert}
          accent={
            (dispatchAnalytics.data?.pending_safety_reviews_count ?? 0) > 0
              ? "rose"
              : "cyan"
          }
          isDemo={isDemo}
          loading={dispatchAnalytics.loading}
          to="/dispatch"
        />
      </section>

      {/* Main Analytics + Device Health Row */}
      <div className="mt-6 grid gap-5 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <FleetActivityChart
            chartSeries={chartSeries}
            loading={events.loading}
            error={events.error}
            isDemo={isDemo}
            onRetry={() => void refreshNow()}
          />
        </div>

        <DeviceHealthPanel
          devices={devices.data.items}
          kpis={kpis}
          driverLookup={driverLookup}
          loading={devices.loading}
          error={devices.error}
          isDemo={isDemo}
          onRetry={() => void refreshNow()}
        />
      </div>

      {/* Alert Summary + Chronological Activity Feed */}
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <FatigueAlertSummaryPanel
          alerts={alerts.data.items}
          kpis={kpis}
          driverLookup={driverLookup}
          loading={alerts.loading}
          error={alerts.error}
          isDemo={isDemo}
          onRetry={() => void refreshNow()}
        />

        <RecentActivityPanel
          items={activityFeed}
          loading={events.loading && sessions.loading && alerts.loading}
          error={events.error}
          isDemo={isDemo}
          onRetry={() => void refreshNow()}
        />
      </div>

      {/* Prototype & Safety Separation Notice */}
      <footer className="mt-6 flex flex-col gap-2 rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-3 text-[11px] text-slate-400 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2">
          <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>
            Driver operational status, device connectivity, monitoring data
            availability, and fatigue alert status are tracked independently.
          </span>
        </div>
        <div className="flex items-center gap-1.5 font-mono text-slate-500">
          <Info className="h-3.5 w-3.5 shrink-0" />
          <span>
            Experimental prototype telemetry — does not establish fitness to
            drive.
          </span>
        </div>
      </footer>
    </div>
  );
}
