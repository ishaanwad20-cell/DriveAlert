import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  GitCompare,
  History,
  Info,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck
} from "lucide-react";

import { MetricCard } from "../components/MetricCard";
import { ModalDialog } from "../components/ModalDialog";
import { PageHeader } from "../components/PageHeader";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { useSmartDispatch } from "../hooks/useSmartDispatch";
import type {
  DispatchCandidateRecommendation,
  DispatchPriority
} from "../types/api";
import { formatTimestampShort } from "../utils/formatters";

function toLocalInputValue(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function defaultDispatchWindow() {
  const now = new Date();
  const s = new Date(now.getTime() + 15 * 60_000);
  const e = new Date(s.getTime() + 4 * 3_600_000);
  return {
    start: toLocalInputValue(s.toISOString()),
    end: toLocalInputValue(e.toISOString())
  };
}

export function SmartDispatchPage() {
  const {
    policy,
    requests,
    availability,
    history,
    analytics,
    selectedRequestId,
    recommendations,
    loading,
    recsLoading,
    error,
    actionError,
    setActionError,
    wsConnectionState,
    refreshAll,
    selectRequest,
    createRequest,
    confirmAssignment,
    completeRequest
  } = useSmartDispatch();

  // Create Request Modal
  const [reqModalOpen, setReqModalOpen] = useState(false);
  const [reqTitle, setReqTitle] = useState("");
  const [reqRoute, setReqRoute] = useState("");
  const [reqVehicle, setReqVehicle] = useState("");
  const [reqQual, setReqQual] = useState("");
  const [reqPriority, setReqPriority] = useState<DispatchPriority>("NORMAL");
  const [reqStartLocal, setReqStartLocal] = useState(
    () => defaultDispatchWindow().start
  );
  const [reqEndLocal, setReqEndLocal] = useState(
    () => defaultDispatchWindow().end
  );
  const [submittingReq, setSubmittingReq] = useState(false);

  // Confirm / Override Modal
  const [confirmCandidate, setConfirmCandidate] =
    useState<DispatchCandidateRecommendation | null>(null);
  const [actorId, setActorId] = useState("fleet_manager");
  const [overrideReason, setOverrideReason] = useState("");
  const [safetyAck, setSafetyAck] = useState(false);
  const [submittingConfirm, setSubmittingConfirm] = useState(false);

  // Side-by-Side Comparison Selection (up to 2 candidate driver_ids)
  const [compareIds, setCompareIds] = useState<string[]>([]);

  const selectedRequest = useMemo(
    () => requests.find((r) => r.request_id === selectedRequestId) ?? null,
    [requests, selectedRequestId]
  );

  const comparedCandidates = useMemo(() => {
    if (!recommendations) return [];
    return recommendations.candidates.filter((c) =>
      compareIds.includes(c.driver_id)
    );
  }, [recommendations, compareIds]);

  function toggleCompare(driverId: string) {
    setCompareIds((prev) => {
      if (prev.includes(driverId)) return prev.filter((id) => id !== driverId);
      if (prev.length >= 2) return [prev[1], driverId];
      return [...prev, driverId];
    });
  }

  async function handleCreateRequest(e: React.FormEvent) {
    e.preventDefault();
    setSubmittingReq(true);
    try {
      await createRequest({
        title: reqTitle.trim(),
        route_description: reqRoute.trim(),
        vehicle_id: reqVehicle.trim() || null,
        required_qualification: reqQual.trim() || null,
        priority: reqPriority,
        scheduled_start: new Date(reqStartLocal).toISOString(),
        scheduled_end: new Date(reqEndLocal).toISOString()
      });
      setReqModalOpen(false);
      setReqTitle("");
      setReqRoute("");
      setReqVehicle("");
      setReqQual("");
    } catch {
      // handled in actionError
    } finally {
      setSubmittingReq(false);
    }
  }

  async function handleConfirmSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedRequest || !confirmCandidate) return;
    const isTop = Boolean(
      confirmCandidate.eligible && confirmCandidate.rank === 1
    );
    setSubmittingConfirm(true);
    try {
      await confirmAssignment(selectedRequest.request_id, {
        driver_id: confirmCandidate.driver_id,
        actor_id: actorId.trim() || "fleet_manager",
        override: !isTop,
        override_reason: !isTop ? overrideReason.trim() : null,
        safety_review_acknowledged: safetyAck
      });
      setConfirmCandidate(null);
      setOverrideReason("");
      setSafetyAck(false);
    } catch {
      // surfaced in actionError
    } finally {
      setSubmittingConfirm(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Smart Driver Dispatch"
        description="Transparent rule-based dispatch ranking with separated readiness dimensions, explainable factors, and manager-controlled confirmations."
        sourceLabel="LIVE API"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              label={
                wsConnectionState === "CONNECTED"
                  ? "WS LIVE"
                  : wsConnectionState
              }
              tone={wsConnectionState === "CONNECTED" ? "success" : "warning"}
              mono
            />
            <button
              type="button"
              onClick={() => void refreshAll()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-blue-500/50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              onClick={() => {
                const win = defaultDispatchWindow();
                setReqStartLocal(win.start);
                setReqEndLocal(win.end);
                setActionError(null);
                setReqModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-600/20 px-3.5 py-1.5 text-xs font-medium text-blue-200 hover:bg-blue-600/30"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>New Dispatch Request</span>
            </button>
          </div>
        }
      />

      {/* Policy Disclaimer Banner */}
      {policy && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-cyan-500/30 bg-cyan-500/5 px-4 py-2.5 text-xs text-cyan-200">
          <div className="flex items-center gap-2">
            <Info className="h-4 w-4 shrink-0 text-cyan-400" />
            <span>
              <strong>{policy.policy_label}</strong> · Min Rest:{" "}
              {policy.min_rest_between_shifts_minutes}m · Telemetry Freshness:{" "}
              {policy.monitoring_freshness_window_sec}s · Offline devices penalize
              monitoring readiness only (never auto-reject or declare fatigue).
            </span>
          </div>
        </div>
      )}

      {error && (
        <div className="mb-5">
          <ErrorState
            title="Unable to Load Dispatch Console"
            message={error}
            onRetry={() => void refreshAll()}
          />
        </div>
      )}

      {actionError && (
        <div className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-xs text-rose-200">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>{actionError}</span>
          </div>
          <button
            type="button"
            onClick={() => setActionError(null)}
            className="text-rose-300 underline hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Operational Dispatch KPIs */}
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          title="Unassigned Requests"
          value={analytics?.open_requests_count ?? 0}
          subtitle={`${analytics?.assigned_requests_count ?? 0} active assigned`}
          icon={ClipboardList}
          accent={
            (analytics?.open_requests_count ?? 0) > 0 ? "amber" : "blue"
          }
          loading={loading}
        />
        <MetricCard
          title="Available Drivers"
          value={analytics?.available_drivers_count ?? 0}
          subtitle={`${availability.length} total drivers evaluated`}
          icon={UserCheck}
          accent="emerald"
          loading={loading}
        />
        <MetricCard
          title="Pending Safety Reviews"
          value={analytics?.pending_safety_reviews_count ?? 0}
          subtitle="Requires manager review ack"
          icon={ShieldAlert}
          accent={
            (analytics?.pending_safety_reviews_count ?? 0) > 0 ? "rose" : "cyan"
          }
          loading={loading}
        />
        <MetricCard
          title="Dispatch Confirmations"
          value={analytics?.total_confirmations ?? 0}
          subtitle={`${analytics?.completed_requests_count ?? 0} completed trips`}
          icon={CheckCircle2}
          accent="blue"
          loading={loading}
        />
        <MetricCard
          title="Manager Override Rate"
          value={`${analytics?.override_rate_pct ?? 0}%`}
          subtitle={`${analytics?.override_count ?? 0} documented overrides`}
          icon={Sparkles}
          accent="cyan"
          loading={loading}
        />
      </section>

      {/* Main Split: Dispatch Queue + Explainable Recommendation Workspace */}
      <div className="mt-6 grid gap-5 lg:grid-cols-3">
        {/* Left Column: Dispatch Requests Queue */}
        <div className="panel-surface rounded-xl p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-100">
              Dispatch Requests
            </h2>
            <span className="font-mono text-xs text-slate-400">
              {requests.length} total
            </span>
          </div>

          {loading ? (
            <LoadingState rows={4} label="Loading dispatch queue..." />
          ) : requests.length === 0 ? (
            <EmptyState
              title="No Dispatch Requests"
              description="Create a route/assignment request to run explainable driver recommendations."
            />
          ) : (
            <div className="space-y-2.5">
              {requests.map((req) => {
                const isSelected = req.request_id === selectedRequestId;
                return (
                  <div
                    key={req.request_id}
                    onClick={() => void selectRequest(req.request_id, false)}
                    className={`cursor-pointer rounded-lg border p-3 transition ${
                      isSelected
                        ? "border-blue-500/60 bg-blue-500/10"
                        : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-sm font-medium text-slate-100">
                        {req.title}
                      </span>
                      <StatusBadge label={req.status} mono />
                    </div>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-400">
                      {req.route_description || "No route description"}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] text-slate-400">
                      <span>{req.priority}</span>
                      <span>
                        {formatTimestampShort(req.scheduled_start)} →{" "}
                        {formatTimestampShort(req.scheduled_end)}
                      </span>
                    </div>
                    {req.assigned_driver_id && (
                      <div className="mt-2 flex items-center justify-between border-t border-slate-800 pt-2 text-[11px]">
                        <span className="font-mono text-emerald-300">
                          Assigned: {req.assigned_driver_id}
                        </span>
                        {req.status === "ASSIGNED" && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void completeRequest(req.request_id);
                            }}
                            className="rounded border border-emerald-500/35 bg-emerald-500/15 px-2 py-0.5 text-emerald-200 hover:bg-emerald-500/25"
                          >
                            Mark Completed
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right 2 Columns: Explainable Recommendations & Comparison */}
        <div className="space-y-5 lg:col-span-2">
          <div className="panel-surface rounded-xl p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">
                  {selectedRequest
                    ? `Candidates for: ${selectedRequest.title}`
                    : "Select a Dispatch Request"}
                </h2>
                <p className="text-xs text-slate-400">
                  {recommendations
                    ? `${recommendations.eligible_count} eligible · ${recommendations.excluded_count} excluded by policy`
                    : "Deterministic multi-factor readiness scoring"}
                </p>
              </div>
              {selectedRequest && (
                <button
                  type="button"
                  onClick={() =>
                    void selectRequest(selectedRequest.request_id, true)
                  }
                  className="rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                >
                  Re-Evaluate & Broadcast
                </button>
              )}
            </div>

            {recsLoading ? (
              <LoadingState rows={4} label="Scoring candidate drivers..." />
            ) : !recommendations || recommendations.candidates.length === 0 ? (
              <EmptyState
                title="No Candidate Evaluations"
                description="Register drivers or select a dispatch request to generate explainable recommendations."
              />
            ) : (
              <div className="space-y-3">
                {recommendations.candidates.map((cand) => {
                  const isCompared = compareIds.includes(cand.driver_id);
                  return (
                    <div
                      key={cand.driver_id}
                      className={`rounded-xl border p-4 ${
                        cand.recommended
                          ? "border-emerald-500/40 bg-emerald-500/5"
                          : cand.eligible
                            ? "border-slate-800 bg-slate-900/60"
                            : "border-slate-800/70 bg-slate-950/60 opacity-85"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            {cand.rank !== null && (
                              <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs font-semibold text-cyan-300">
                                #{cand.rank}
                              </span>
                            )}
                            <span className="text-sm font-semibold text-slate-100">
                              {cand.full_name}
                            </span>
                            <span className="font-mono text-xs text-slate-400">
                              ({cand.employee_code})
                            </span>
                            {cand.recommended && (
                              <StatusBadge
                                label="TOP RECOMMENDED"
                                tone="success"
                                mono
                              />
                            )}
                            {!cand.eligible && (
                              <StatusBadge
                                label="EXCLUDED"
                                tone="danger"
                                mono
                              />
                            )}
                            {cand.requires_safety_review && (
                              <StatusBadge
                                label="SAFETY REVIEW REQUIRED"
                                tone="warning"
                                mono
                              />
                            )}
                          </div>

                          <p className="text-xs text-slate-300">
                            {cand.explanation_summary}
                          </p>

                          {/* Separated 6-Layer Operational Badges */}
                          <div className="flex flex-wrap gap-1.5 pt-1">
                            <StatusBadge
                              label={`Duty: ${cand.availability.duty_status}`}
                              showDot={false}
                              mono
                            />
                            <StatusBadge
                              label={`Shift: ${cand.availability.shift_status_detail}`}
                              showDot={false}
                              mono
                            />
                            <StatusBadge
                              label={`Device: ${cand.availability.device_status}`}
                              tone={
                                cand.availability.device_status === "CONNECTED"
                                  ? "success"
                                  : "warning"
                              }
                              showDot={false}
                              mono
                            />
                            <StatusBadge
                              label={`Telemetry: ${cand.availability.monitoring_status}`}
                              showDot={false}
                              mono
                            />
                            <StatusBadge
                              label={`Safety: ${cand.availability.safety_review_status}`}
                              tone={
                                cand.requires_safety_review ? "warning" : "info"
                              }
                              showDot={false}
                              mono
                            />
                          </div>
                        </div>

                        <div className="flex flex-col items-end gap-2">
                          <div className="text-right">
                            <p className="font-mono text-xl font-bold text-slate-100">
                              {cand.total_score.toFixed(1)}
                            </p>
                            <p className="font-mono text-[10px] uppercase text-slate-400">
                              / 100 pts
                            </p>
                          </div>

                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => toggleCompare(cand.driver_id)}
                              className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 text-[11px] font-medium ${
                                isCompared
                                  ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                                  : "border-slate-700 bg-slate-900 text-slate-300 hover:border-slate-500"
                              }`}
                            >
                              <GitCompare className="h-3 w-3" />
                              <span>{isCompared ? "Comparing" : "Compare"}</span>
                            </button>

                            {selectedRequest?.status === "OPEN" && (
                              <button
                                type="button"
                                onClick={() => {
                                  setActionError(null);
                                  setConfirmCandidate(cand);
                                  setOverrideReason("");
                                  setSafetyAck(false);
                                }}
                                className={`inline-flex items-center gap-1 rounded border px-3 py-1 text-[11px] font-medium ${
                                  cand.eligible && cand.rank === 1
                                    ? "border-emerald-500/40 bg-emerald-600/25 text-emerald-100 hover:bg-emerald-600/35"
                                    : "border-amber-500/40 bg-amber-600/20 text-amber-100 hover:bg-amber-600/30"
                                }`}
                              >
                                <ShieldCheck className="h-3 w-3" />
                                <span>
                                  {cand.eligible && cand.rank === 1
                                    ? "Confirm Driver"
                                    : "Override & Assign"}
                                </span>
                              </button>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Factor Breakdown Grid */}
                      <div className="mt-3 grid gap-2 border-t border-slate-800/80 pt-3 sm:grid-cols-2 lg:grid-cols-3">
                        {cand.factor_scores.map((f) => (
                          <div
                            key={f.factor_name}
                            className="rounded-lg border border-slate-800/70 bg-slate-900/70 p-2 text-[11px]"
                          >
                            <div className="flex items-center justify-between font-mono text-slate-300">
                              <span>{f.factor_name}</span>
                              <span className="text-cyan-300">
                                {f.weighted_points}/{f.weight}
                              </span>
                            </div>
                            <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                              <div
                                className="h-full rounded-full bg-cyan-400"
                                style={{
                                  width: `${Math.min(100, Math.round(f.raw_score_0_to_1 * 100))}%`
                                }}
                              />
                            </div>
                            <p className="mt-1 text-slate-400">{f.rationale}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Side-by-Side Candidate Comparison */}
          {comparedCandidates.length > 0 && (
            <div className="panel-surface rounded-xl p-5">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <GitCompare className="h-4 w-4 text-cyan-400" />
                  <h3 className="text-sm font-semibold text-slate-100">
                    Candidate Comparison ({comparedCandidates.length}/2)
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => setCompareIds([])}
                  className="text-xs text-slate-400 hover:text-slate-200"
                >
                  Clear
                </button>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {comparedCandidates.map((cand) => (
                  <div
                    key={cand.driver_id}
                    className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 text-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-100">
                        {cand.full_name}
                      </span>
                      <span className="font-mono text-cyan-300">
                        {cand.total_score.toFixed(1)} pts
                      </span>
                    </div>
                    <p className="mt-1 text-slate-400">
                      Rest:{" "}
                      {cand.availability.rest_minutes_since_last_shift !== null
                        ? `${cand.availability.rest_minutes_since_last_shift} min`
                        : "No prior shift"}{" "}
                      · Unresolved alerts:{" "}
                      {cand.availability.unresolved_alert_count}
                    </p>
                    <ul className="mt-2 space-y-1 font-mono text-[11px] text-slate-300">
                      {cand.factor_scores.map((f) => (
                        <li key={f.factor_name} className="flex justify-between">
                          <span>{f.factor_name}</span>
                          <span>
                            {f.weighted_points} / {f.weight}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Dispatch Audit History */}
      <section className="panel-surface mt-6 rounded-xl p-5">
        <div className="mb-4 flex items-center gap-2">
          <History className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold text-slate-100">
            Dispatch Assignment & Manager Override History
          </h2>
        </div>

        {history.length === 0 ? (
          <p className="text-xs text-slate-500">
            No dispatch confirmations or overrides recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Timestamp</th>
                  <th className="py-2 pr-3">Request</th>
                  <th className="py-2 pr-3">Driver</th>
                  <th className="py-2 pr-3">Decision</th>
                  <th className="py-2 pr-3">Rank / Score</th>
                  <th className="py-2 pr-3">Manager & Rationale</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {history.map((item) => (
                  <tr key={item.dispatch_assignment_id}>
                    <td className="py-2.5 pr-3 font-mono text-slate-400">
                      {formatTimestampShort(item.decided_at)}
                    </td>
                    <td className="py-2.5 pr-3 font-medium text-slate-200">
                      {item.request_title || item.request_id}
                    </td>
                    <td className="py-2.5 pr-3 text-slate-200">
                      {item.driver_name || item.driver_id}
                    </td>
                    <td className="py-2.5 pr-3">
                      <StatusBadge
                        label={item.decision_type}
                        tone={
                          item.decision_type === "OVERRIDDEN"
                            ? "warning"
                            : "success"
                        }
                        mono
                      />
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-300">
                      {item.recommended_rank !== null
                        ? `#${item.recommended_rank}`
                        : "Excluded"}{" "}
                      (
                      {item.recommendation_score !== null
                        ? item.recommendation_score.toFixed(1)
                        : "—"}
                      )
                    </td>
                    <td className="py-2.5 pr-3 text-slate-300">
                      <span className="font-mono text-slate-400">
                        {item.decided_by}:
                      </span>{" "}
                      {item.override_reason || item.explanation_summary}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* New Dispatch Request Modal */}
      <ModalDialog
        open={reqModalOpen}
        onClose={() => setReqModalOpen(false)}
        title="Create Dispatch Request"
        subtitle="Specify route window and requirements for rule-based driver ranking"
      >
        <form
          onSubmit={(e) => void handleCreateRequest(e)}
          className="space-y-4 p-5"
        >
          <div>
            <label className="mb-1 block text-xs text-slate-300">Title *</label>
            <input
              required
              value={reqTitle}
              onChange={(e) => setReqTitle(e.target.value)}
              placeholder="e.g., Northern Freight Corridor"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-300">
              Route / Assignment Description
            </label>
            <textarea
              rows={2}
              value={reqRoute}
              onChange={(e) => setReqRoute(e.target.value)}
              placeholder="Hub Alpha -> Depot B (night highway segment)"
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Start Time *
              </label>
              <input
                type="datetime-local"
                required
                value={reqStartLocal}
                onChange={(e) => setReqStartLocal(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                End Time *
              </label>
              <input
                type="datetime-local"
                required
                value={reqEndLocal}
                onChange={(e) => setReqEndLocal(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Vehicle ID (Optional)
              </label>
              <input
                value={reqVehicle}
                onChange={(e) => setReqVehicle(e.target.value)}
                placeholder="TRK-500"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Required Qualification (Optional)
              </label>
              <input
                value={reqQual}
                onChange={(e) => setReqQual(e.target.value)}
                placeholder="HEAVY_TRUCK"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-300">Priority</label>
            <select
              value={reqPriority}
              onChange={(e) =>
                setReqPriority(e.target.value as DispatchPriority)
              }
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
            >
              <option value="LOW">LOW</option>
              <option value="NORMAL">NORMAL</option>
              <option value="HIGH">HIGH</option>
              <option value="URGENT">URGENT</option>
            </select>
          </div>
          <div className="flex justify-end gap-2 border-t border-slate-800 pt-3">
            <button
              type="button"
              onClick={() => setReqModalOpen(false)}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submittingReq}
              className="rounded-lg border border-blue-500/40 bg-blue-600/25 px-4 py-2 text-xs font-medium text-blue-100 hover:bg-blue-600/35"
            >
              {submittingReq ? "Creating..." : "Create & Rank Candidates"}
            </button>
          </div>
        </form>
      </ModalDialog>

      {/* Confirm / Override Modal */}
      <ModalDialog
        open={confirmCandidate !== null}
        onClose={() => setConfirmCandidate(null)}
        title={
          confirmCandidate?.eligible && confirmCandidate.rank === 1
            ? "Confirm Recommended Dispatch"
            : "Manager Override & Dispatch Assignment"
        }
        subtitle={
          confirmCandidate
            ? `${confirmCandidate.full_name} (${confirmCandidate.total_score.toFixed(1)} pts)`
            : undefined
        }
      >
        {confirmCandidate && (
          <form
            onSubmit={(e) => void handleConfirmSubmit(e)}
            className="space-y-4 p-5 text-xs"
          >
            <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-slate-300">
              {confirmCandidate.explanation_summary}
            </div>

            {confirmCandidate.requires_safety_review && (
              <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-200">
                <input
                  type="checkbox"
                  checked={safetyAck}
                  onChange={(e) => setSafetyAck(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  I confirm I have reviewed this driver&apos;s unresolved safety
                  alert(s) and authorize dispatch assignment.
                </span>
              </label>
            )}

            <div>
              <label className="mb-1 block text-slate-300">
                Manager Actor ID *
              </label>
              <input
                required
                value={actorId}
                onChange={(e) => setActorId(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
              />
            </div>

            {(!confirmCandidate.eligible || confirmCandidate.rank !== 1) && (
              <div>
                <label className="mb-1 block text-amber-300">
                  Recorded Override Reason * (required for non-top or excluded
                  driver)
                </label>
                <textarea
                  required
                  rows={2}
                  value={overrideReason}
                  onChange={(e) => setOverrideReason(e.target.value)}
                  placeholder="Document why this driver is selected instead of top recommendation..."
                  className="w-full rounded-lg border border-amber-500/40 bg-slate-900 px-3 py-2 text-slate-100"
                />
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-slate-800 pt-3">
              <button
                type="button"
                onClick={() => setConfirmCandidate(null)}
                className="rounded-lg border border-slate-700 px-4 py-2 text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submittingConfirm}
                className="rounded-lg border border-emerald-500/40 bg-emerald-600/25 px-4 py-2 font-medium text-emerald-100 hover:bg-emerald-600/35"
              >
                {submittingConfirm ? "Confirming..." : "Confirm Assignment"}
              </button>
            </div>
          </form>
        )}
      </ModalDialog>
    </div>
  );
}
