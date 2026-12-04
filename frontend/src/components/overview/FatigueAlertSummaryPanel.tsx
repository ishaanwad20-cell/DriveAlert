import { AlertTriangle, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorState, LoadingState } from "../StateViews";
import { StatusBadge } from "../StatusBadge";
import type { AlertResponse, DriverResponse } from "../../types/api";
import { formatRelativeTime, formatTimestampShort } from "../../utils/formatters";
import type { OverviewKpiSummary } from "../../utils/overviewAggregation";

interface FatigueAlertSummaryPanelProps {
  alerts: AlertResponse[];
  kpis: OverviewKpiSummary;
  driverLookup: Record<string, DriverResponse>;
  loading: boolean;
  error: string | null;
  isDemo: boolean;
  onRetry: () => void;
}

export function FatigueAlertSummaryPanel({
  alerts,
  kpis,
  driverLookup,
  loading,
  error,
  isDemo,
  onRetry
}: FatigueAlertSummaryPanelProps) {
  return (
    <section className="panel-surface flex flex-col justify-between rounded-xl p-5">
      <div>
        <div className="mb-4 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Fatigue & System Alert Summary
            </h2>
            {isDemo && (
              <StatusBadge label="DEMO" tone="demo" showDot={false} mono />
            )}
          </div>

          <Link
            to="/events"
            className="text-xs font-medium text-blue-400 transition hover:text-cyan-300"
          >
            Open Fatigue Events →
          </Link>
        </div>

        <div className="mb-4 grid grid-cols-3 gap-2.5">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Open Alerts
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold text-slate-100 tabular-nums">
              {kpis.openAlertsCount}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Unacknowledged
            </p>
            <p
              className={`mt-0.5 font-mono text-lg font-semibold tabular-nums ${
                kpis.unacknowledgedAlertsCount > 0
                  ? "text-rose-300"
                  : "text-slate-200"
              }`}
            >
              {kpis.unacknowledgedAlertsCount}
            </p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
              Total Logged
            </p>
            <p className="mt-0.5 font-mono text-lg font-semibold text-slate-300 tabular-nums">
              {kpis.alertsTotal}
            </p>
          </div>
        </div>

        {loading ? (
          <LoadingState rows={3} label="Loading alert queue summary..." />
        ) : error && !isDemo ? (
          <ErrorState
            title="Alert Summary Unavailable"
            message={error}
            onRetry={onRetry}
          />
        ) : alerts.length === 0 ? (
          <EmptyState
            title="No Fatigue or System Alerts"
            description="No alerts have been emitted by the decision engine yet."
          />
        ) : (
          <div className="space-y-2.5">
            {alerts.slice(0, 5).map((alert) => {
              const driver = alert.driver_id
                ? driverLookup[alert.driver_id]
                : undefined;

              return (
                <div
                  key={alert.alert_id}
                  className="rounded-lg border border-slate-800/80 bg-slate-900/50 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusBadge label={alert.level} mono />
                      <StatusBadge label={alert.acknowledgement_status} />
                    </div>
                    <span
                      title={formatTimestampShort(alert.created_at)}
                      className="font-mono text-[11px] text-slate-400 tabular-nums"
                    >
                      {formatTimestampShort(alert.created_at)} (
                      {formatRelativeTime(alert.created_at)})
                    </span>
                  </div>

                  <p className="mt-2 text-xs text-slate-200">
                    {alert.reason || alert.decision_state}
                  </p>

                  <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
                    <span>
                      Driver:{" "}
                      {driver
                        ? `${driver.full_name} (${driver.employee_code})`
                        : alert.driver_id || "Unlinked"}
                    </span>
                    <span>Device: {alert.device_id || "—"}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-500">
        <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-slate-400" />
        <span>
          Read-only summary — alerts require explicit manager review on{" "}
          <Link to="/events" className="text-blue-400 hover:underline">
            Fatigue Events
          </Link>
          .
        </span>
      </div>
    </section>
  );
}
