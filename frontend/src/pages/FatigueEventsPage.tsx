import { useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  ShieldCheck
} from "lucide-react";

import { ModalDialog } from "../components/ModalDialog";
import { PageHeader } from "../components/PageHeader";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { useFatigueEvents } from "../hooks/useFatigueEvents";
import type {
  AcknowledgementStatus,
  AlertLevel,
  AlertResponse
} from "../types/api";
import { formatRelativeTime, formatTimestampShort } from "../utils/formatters";

const STATUS_FILTERS: Array<AcknowledgementStatus | "ALL"> = [
  "ALL",
  "UNACKNOWLEDGED",
  "ACKNOWLEDGED",
  "RESOLVED"
];

const LEVEL_FILTERS: Array<AlertLevel | "ALL"> = [
  "ALL",
  "HIGH_PRIORITY",
  "WARNING",
  "SYSTEM",
  "INFO"
];

export function FatigueEventsPage() {
  const [statusFilter, setStatusFilter] = useState<
    AcknowledgementStatus | "ALL"
  >("ALL");
  const [levelFilter, setLevelFilter] = useState<AlertLevel | "ALL">("ALL");

  const [actionAlert, setActionAlert] = useState<AlertResponse | null>(null);
  const [actionKind, setActionKind] = useState<"acknowledge" | "resolve">(
    "acknowledge"
  );
  const [actorId, setActorId] = useState<string>("fleet_manager");
  const [notes, setNotes] = useState<string>("");
  const [managerToken, setManagerToken] = useState<string>("");
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [bannerSuccess, setBannerSuccess] = useState<string | null>(null);

  const {
    alerts,
    events,
    driverLookup,
    alertsTotal,
    eventsTotal,
    loading,
    refreshing,
    error,
    lastSyncedAt,
    wsConnectionState,
    refresh,
    acknowledgeAlertAction,
    resolveAlertAction
  } = useFatigueEvents({ statusFilter, levelFilter });

  function openActionDialog(
    alert: AlertResponse,
    kind: "acknowledge" | "resolve"
  ) {
    setActionAlert(alert);
    setActionKind(kind);
    setNotes("");
    setActionError(null);
  }

  async function handleSubmitAction(event: FormEvent) {
    event.preventDefault();
    if (!actionAlert || submitting) return;

    const cleanActor = actorId.trim();
    if (!cleanActor) {
      setActionError("Manager actor ID is required.");
      return;
    }

    setSubmitting(true);
    setActionError(null);

    try {
      const payload = {
        actor_id: cleanActor,
        notes: notes.trim() || null
      };
      const updated =
        actionKind === "acknowledge"
          ? await acknowledgeAlertAction(
              actionAlert.alert_id,
              payload,
              managerToken
            )
          : await resolveAlertAction(
              actionAlert.alert_id,
              payload,
              managerToken
            );

      setBannerSuccess(
        `Alert ${updated.alert_id} marked ${updated.acknowledgement_status} by ${cleanActor}.`
      );
      setActionAlert(null);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Alert action failed"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Fatigue Events & Alerts"
        description={`Live alert triage queue (${alertsTotal} alerts, ${eventsTotal} events) synchronized with Module 9 REST and /ws/fleet broadcasts.`}
        sourceLabel={error ? undefined : "LIVE API"}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <StatusBadge
              label={
                wsConnectionState === "CONNECTED"
                  ? "WS STREAM LIVE"
                  : `WS ${wsConnectionState}`
              }
              tone={wsConnectionState === "CONNECTED" ? "success" : "warning"}
              mono
            />

            <span className="font-mono text-xs text-slate-400">
              Synced: {formatTimestampShort(lastSyncedAt)}
            </span>

            <button
              type="button"
              onClick={() => void refresh()}
              disabled={refreshing}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white disabled:opacity-60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              />
              <span>Refresh</span>
            </button>
          </div>
        }
      />

      {bannerSuccess && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-emerald-500/35 bg-emerald-950/25 px-4 py-2.5 text-xs text-emerald-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            <span>{bannerSuccess}</span>
          </div>
          <button
            type="button"
            onClick={() => setBannerSuccess(null)}
            className="text-emerald-300 hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Filters */}
      <div className="mb-5 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-1.5">
          {STATUS_FILTERS.map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                statusFilter === st
                  ? "border-blue-500/40 bg-blue-500/15 text-blue-200"
                  : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {LEVEL_FILTERS.map((lvl) => (
            <button
              key={lvl}
              type="button"
              onClick={() => setLevelFilter(lvl)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                levelFilter === lvl
                  ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"
                  : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
              }`}
            >
              {lvl.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <LoadingState rows={5} label="Loading fleet alerts & monitoring events..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load Alerts"
          message={error}
          onRetry={() => void refresh()}
        />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Alert Triage Queue */}
          <section className="panel-surface rounded-xl p-5 lg:col-span-7">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 text-amber-400" />
                <h2 className="text-sm font-semibold text-slate-100">
                  Authoritative Alerts ({alerts.length})
                </h2>
              </div>
              <span className="font-mono text-[11px] text-slate-400">
                POST /api/alerts/&#123;id&#125;/acknowledge | resolve
              </span>
            </div>

            {alerts.length === 0 ? (
              <EmptyState
                title="No Matching Alerts"
                description="No alerts match the selected acknowledgement status or severity filter."
              />
            ) : (
              <div className="space-y-3">
                {alerts.map((alert) => {
                  const driver = alert.driver_id
                    ? driverLookup[alert.driver_id]
                    : undefined;
                  const isResolved =
                    alert.acknowledgement_status === "RESOLVED";
                  const isAcknowledged =
                    alert.acknowledgement_status === "ACKNOWLEDGED";

                  return (
                    <div
                      key={alert.alert_id}
                      className="rounded-xl border border-slate-800/90 bg-slate-900/50 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge label={alert.level} mono />
                          <StatusBadge label={alert.acknowledgement_status} />
                          <span className="font-mono text-[11px] text-slate-500">
                            {alert.alert_id}
                          </span>
                        </div>
                        <span className="font-mono text-[11px] text-slate-400 tabular-nums">
                          {formatTimestampShort(alert.created_at)} (
                          {formatRelativeTime(alert.created_at)})
                        </span>
                      </div>

                      <p className="mt-2.5 text-sm text-slate-100">
                        {alert.reason}
                      </p>

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
                        <span>
                          Driver:{" "}
                          {driver
                            ? `${driver.full_name} (${driver.employee_code})`
                            : alert.driver_id || "—"}
                        </span>
                        <span>Device: {alert.device_id || "—"}</span>
                        <span>State: {alert.decision_state}</span>
                      </div>

                      {(alert.acknowledged_by || alert.resolved_by) && (
                        <p className="mt-2 font-mono text-[11px] text-slate-400">
                          {alert.acknowledged_by
                            ? `Ack by ${alert.acknowledged_by} (${formatTimestampShort(
                                alert.acknowledged_at
                              )})`
                            : ""}
                          {alert.acknowledged_by && alert.resolved_by
                            ? " · "
                            : ""}
                          {alert.resolved_by
                            ? `Resolved by ${alert.resolved_by} (${formatTimestampShort(
                                alert.resolved_at
                              )})`
                            : ""}
                        </p>
                      )}

                      {!isResolved && (
                        <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-slate-800/70 pt-3">
                          {!isAcknowledged && (
                            <button
                              type="button"
                              onClick={() =>
                                openActionDialog(alert, "acknowledge")
                              }
                              className="rounded-lg border border-blue-500/40 bg-blue-500/15 px-3 py-1.5 text-xs font-medium text-blue-200 transition hover:bg-blue-500/25"
                            >
                              Acknowledge Alert
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => openActionDialog(alert, "resolve")}
                            className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/25"
                          >
                            Resolve Alert
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Live Monitoring Events Stream */}
          <section className="panel-surface rounded-xl p-5 lg:col-span-5">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-cyan-400" />
                <h2 className="text-sm font-semibold text-slate-100">
                  Monitoring Event Stream ({events.length})
                </h2>
              </div>
            </div>

            {events.length === 0 ? (
              <EmptyState
                title="No Monitoring Events"
                description="Incoming telemetry windows from /ws/fleet and /api/monitoring/events appear here."
              />
            ) : (
              <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-900/40">
                {events.slice(0, 25).map((ev) => (
                  <div key={ev.event_id} className="px-3.5 py-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge label={ev.alert_level} mono />
                        <StatusBadge label={ev.decision_state} mono />
                      </div>
                      <span className="font-mono text-[11px] text-slate-400">
                        {formatRelativeTime(ev.timestamp)}
                      </span>
                    </div>
                    <p className="mt-1.5 text-slate-200">
                      {ev.explanation || "Monitoring event persisted"}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-slate-500">
                      {ev.event_id} · {ev.contributing_modalities.join("+") || "NONE"}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      <ModalDialog
        open={actionAlert !== null}
        onClose={() => setActionAlert(null)}
        title={
          actionKind === "acknowledge"
            ? "Acknowledge Alert"
            : "Resolve Alert"
        }
        subtitle={
          actionAlert
            ? `${actionAlert.alert_id} (${actionAlert.level})`
            : undefined
        }
      >
        <form onSubmit={(e) => void handleSubmitAction(e)} className="space-y-4">
          {actionError && (
            <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {actionError}
            </div>
          )}

          <div>
            <label
              htmlFor="alert-actor-id"
              className="block text-xs font-medium text-slate-300"
            >
              Manager Actor ID <span className="text-rose-400">*</span>
            </label>
            <input
              id="alert-actor-id"
              type="text"
              value={actorId}
              onChange={(e) => setActorId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="alert-manager-token"
              className="block text-xs font-medium text-slate-300"
            >
              Manager Bearer Token (Required only if DRIVEALERT_MANAGER_TOKEN is
              set)
            </label>
            <input
              id="alert-manager-token"
              type="password"
              value={managerToken}
              onChange={(e) => setManagerToken(e.target.value)}
              placeholder="Optional — kept in memory only"
              autoComplete="off"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="alert-action-notes"
              className="block text-xs font-medium text-slate-300"
            >
              Operator Notes (Optional)
            </label>
            <textarea
              id="alert-action-notes"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g., Contacted driver by radio to schedule rest break"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-slate-800 pt-4">
            <button
              type="button"
              onClick={() => setActionAlert(null)}
              disabled={submitting}
              className="rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:text-white"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg border border-blue-500/50 bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:opacity-50"
            >
              {submitting
                ? "Submitting..."
                : actionKind === "acknowledge"
                  ? "Confirm Acknowledge"
                  : "Confirm Resolve"}
            </button>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
