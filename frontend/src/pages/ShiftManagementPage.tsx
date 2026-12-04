import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  CheckCircle2,
  Clock,
  Coffee,
  History,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
  ShieldAlert,
  UserMinus,
  UserPlus,
  Users
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";

import { MetricCard } from "../components/MetricCard";
import { ModalDialog } from "../components/ModalDialog";
import { PageHeader } from "../components/PageHeader";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";
import { StatusBadge } from "../components/StatusBadge";
import { useShifts } from "../hooks/useShifts";
import type {
  BreakWindowPayload,
  ScheduledShiftStatus,
  ShiftResponse
} from "../types/api";
import { formatTimestampShort } from "../utils/formatters";

type ViewHorizon = "DAY" | "WEEK" | "ALL";
type StatusFilter = "ALL" | ScheduledShiftStatus;

function toLocalInputValue(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function defaultShiftTimes(): { start: string; end: string } {
  const now = new Date();
  now.setMinutes(0, 0, 0);
  const start = new Date(now.getTime() + 30 * 60_000);
  const end = new Date(start.getTime() + 8 * 3_600_000);
  return {
    start: toLocalInputValue(start.toISOString()),
    end: toLocalInputValue(end.toISOString())
  };
}

function intervalsOverlap(
  aStart: string,
  aEnd: string,
  bStart: string,
  bEnd: string
): boolean {
  const a0 = new Date(aStart).getTime();
  const a1 = new Date(aEnd).getTime();
  const b0 = new Date(bStart).getTime();
  const b1 = new Date(bEnd).getTime();
  return a0 < b1 && b0 < a1;
}

export function ShiftManagementPage() {
  const {
    shifts,
    drivers,
    analytics,
    loading,
    error,
    actionError,
    setActionError,
    wsConnectionState,
    refreshAll,
    createShift,
    updateShift,
    assignDriver,
    unassignDriver,
    checkInDriver,
    checkOutDriver,
    fetchDriverHistory
  } = useShifts();

  const [viewHorizon, setViewHorizon] = useState<ViewHorizon>("WEEK");
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");
  const [driverFilter, setDriverFilter] = useState<string>("ALL");

  // Create / Edit Modal State
  const [modalOpen, setModalOpen] = useState(false);
  const [editingShift, setEditingShift] = useState<ShiftResponse | null>(null);
  const [shiftName, setShiftName] = useState("");
  const [startLocal, setStartLocal] = useState(() => defaultShiftTimes().start);
  const [endLocal, setEndLocal] = useState(() => defaultShiftTimes().end);
  const [requiredDrivers, setRequiredDrivers] = useState(1);
  const [vehicleId, setVehicleId] = useState("");
  const [requiredQual, setRequiredQual] = useState("");
  const [shiftStatusEdit, setShiftStatusEdit] =
    useState<ScheduledShiftStatus>("SCHEDULED");
  const [selectedDriverIds, setSelectedDriverIds] = useState<string[]>([]);
  const [breaksDraft, setBreaksDraft] = useState<BreakWindowPayload[]>([]);
  const [notesDraft, setNotesDraft] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Assign Driver Modal
  const [assignTargetShift, setAssignTargetShift] =
    useState<ShiftResponse | null>(null);
  const [assignDriverId, setAssignDriverId] = useState("");

  // Driver Shift History Modal
  const [historyDriverId, setHistoryDriverId] = useState<string | null>(null);
  const [historyItems, setHistoryItems] = useState<ShiftResponse[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);

  const visibleShifts = useMemo(() => {
    const nowMs = Date.now();
    const horizonMs =
      viewHorizon === "DAY"
        ? 24 * 3_600_000
        : viewHorizon === "WEEK"
          ? 7 * 24 * 3_600_000
          : Infinity;

    return shifts
      .filter((s) => {
        if (statusFilter !== "ALL" && s.status !== statusFilter) return false;
        if (
          driverFilter !== "ALL" &&
          !s.assignments.some(
            (a) =>
              a.driver_id === driverFilter &&
              a.assignment_status !== "UNASSIGNED"
          )
        ) {
          return false;
        }
        if (horizonMs !== Infinity) {
          const st = new Date(s.start_time).getTime();
          const en = new Date(s.end_time).getTime();
          if (en < nowMs - 12 * 3_600_000 || st > nowMs + horizonMs) {
            return false;
          }
        }
        return true;
      })
      .sort(
        (a, b) =>
          new Date(a.start_time).getTime() - new Date(b.start_time).getTime()
      );
  }, [shifts, viewHorizon, statusFilter, driverFilter]);

  const chartData = useMemo(
    () =>
      visibleShifts.slice(0, 10).map((s) => ({
        name:
          s.shift_name.length > 16
            ? `${s.shift_name.slice(0, 14)}..`
            : s.shift_name,
        coverage: s.coverage_pct,
        checkedIn: s.checked_in_count,
        required: s.required_drivers
      })),
    [visibleShifts]
  );

  // Real-time overlap conflict check before submitting create/edit/assign
  const modalOverlapWarnings = useMemo(() => {
    if (!startLocal || !endLocal) return [];
    const sIso = new Date(startLocal).toISOString();
    const eIso = new Date(endLocal).toISOString();
    const checkIds = editingShift
      ? editingShift.assignments
          .filter(
            (a) =>
              a.assignment_status === "ASSIGNED" ||
              a.assignment_status === "CHECKED_IN"
          )
          .map((a) => a.driver_id)
      : selectedDriverIds;

    const warnings: string[] = [];
    for (const dId of checkIds) {
      const conflict = shifts.find(
        (other) =>
          other.shift_id !== editingShift?.shift_id &&
          (other.status === "SCHEDULED" || other.status === "ACTIVE") &&
          other.assignments.some(
            (a) =>
              a.driver_id === dId &&
              (a.assignment_status === "ASSIGNED" ||
                a.assignment_status === "CHECKED_IN")
          ) &&
          intervalsOverlap(sIso, eIso, other.start_time, other.end_time)
      );
      if (conflict) {
        warnings.push(
          `Driver ${dId} already assigned to overlapping shift "${conflict.shift_name}"`
        );
      }
    }
    return warnings;
  }, [startLocal, endLocal, editingShift, selectedDriverIds, shifts]);

  const assignConflictWarning = useMemo(() => {
    if (!assignTargetShift || !assignDriverId) return null;
    const conflict = shifts.find(
      (other) =>
        other.shift_id !== assignTargetShift.shift_id &&
        (other.status === "SCHEDULED" || other.status === "ACTIVE") &&
        other.assignments.some(
          (a) =>
            a.driver_id === assignDriverId &&
            (a.assignment_status === "ASSIGNED" ||
              a.assignment_status === "CHECKED_IN")
        ) &&
        intervalsOverlap(
          assignTargetShift.start_time,
          assignTargetShift.end_time,
          other.start_time,
          other.end_time
        )
    );
    return conflict
      ? `Conflict warning: overlaps shift "${conflict.shift_name}" (${formatTimestampShort(conflict.start_time)})`
      : null;
  }, [assignTargetShift, assignDriverId, shifts]);

  function openCreateModal() {
    const def = defaultShiftTimes();
    setEditingShift(null);
    setShiftName("");
    setStartLocal(def.start);
    setEndLocal(def.end);
    setRequiredDrivers(1);
    setVehicleId("");
    setRequiredQual("");
    setShiftStatusEdit("SCHEDULED");
    setSelectedDriverIds([]);
    setBreaksDraft([]);
    setNotesDraft("");
    setActionError(null);
    setModalOpen(true);
  }

  function openEditModal(shift: ShiftResponse) {
    setEditingShift(shift);
    setShiftName(shift.shift_name);
    setStartLocal(toLocalInputValue(shift.start_time));
    setEndLocal(toLocalInputValue(shift.end_time));
    setRequiredDrivers(shift.required_drivers);
    setVehicleId(shift.vehicle_id || "");
    setRequiredQual(shift.required_qualification || "");
    setShiftStatusEdit(shift.status as ScheduledShiftStatus);
    setBreaksDraft(
      shift.break_schedule.map((b) => ({
        break_id: b.break_id,
        label: b.label,
        start_time: toLocalInputValue(b.start_time),
        end_time: toLocalInputValue(b.end_time)
      }))
    );
    setNotesDraft(shift.notes || "");
    setActionError(null);
    setModalOpen(true);
  }

  async function handleSaveShift(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const normalizedBreaks: BreakWindowPayload[] = breaksDraft.map((b) => ({
        break_id: b.break_id ?? undefined,
        label: b.label || "Scheduled Break",
        start_time: new Date(b.start_time).toISOString(),
        end_time: new Date(b.end_time).toISOString()
      }));

      if (editingShift) {
        await updateShift(editingShift.shift_id, {
          shift_name: shiftName.trim(),
          start_time: new Date(startLocal).toISOString(),
          end_time: new Date(endLocal).toISOString(),
          required_drivers: requiredDrivers,
          vehicle_id: vehicleId.trim() || null,
          required_qualification: requiredQual.trim() || null,
          status: shiftStatusEdit,
          break_schedule: normalizedBreaks,
          notes: notesDraft.trim() || null
        });
      } else {
        await createShift({
          shift_name: shiftName.trim(),
          start_time: new Date(startLocal).toISOString(),
          end_time: new Date(endLocal).toISOString(),
          required_drivers: requiredDrivers,
          vehicle_id: vehicleId.trim() || null,
          required_qualification: requiredQual.trim() || null,
          break_schedule: normalizedBreaks,
          driver_ids: selectedDriverIds,
          notes: notesDraft.trim() || null
        });
      }
      setModalOpen(false);
    } catch {
      // Action error displayed via hook state
    } finally {
      setSubmitting(false);
    }
  }

  async function handleOpenDriverHistory(driverId: string) {
    setHistoryDriverId(driverId);
    setHistoryLoading(true);
    try {
      const list = await fetchDriverHistory(driverId);
      setHistoryItems(list);
    } finally {
      setHistoryLoading(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Shift Management"
        description="Schedule driver shifts, break windows, check-in/check-out attendance, overlap protection, and fleet coverage."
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
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-blue-500/50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              onClick={openCreateModal}
              className="inline-flex items-center gap-1.5 rounded-lg border border-blue-500/40 bg-blue-600/20 px-3.5 py-1.5 text-xs font-medium text-blue-200 transition hover:bg-blue-600/30"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>New Shift</span>
            </button>
          </div>
        }
      />

      {error && (
        <div className="mb-5">
          <ErrorState
            title="Unable to Load Shifts"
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

      {/* KPI Strip */}
      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          title="Active Shifts"
          value={analytics?.active_count ?? 0}
          subtitle={`${analytics?.scheduled_count ?? 0} scheduled upcoming`}
          icon={CalendarClock}
          accent="emerald"
          loading={loading}
        />
        <MetricCard
          title="Staffing Coverage"
          value={`${analytics?.coverage_pct ?? 0}%`}
          subtitle={`${analytics?.total_assigned_slots ?? 0} / ${analytics?.total_required_slots ?? 0} slots filled`}
          icon={Users}
          accent="blue"
          loading={loading}
        />
        <MetricCard
          title="Shift Utilization"
          value={`${analytics?.utilization_pct ?? 0}%`}
          subtitle={`${analytics?.checked_in_active_count ?? 0} checked-in active`}
          icon={CheckCircle2}
          accent="cyan"
          loading={loading}
        />
        <MetricCard
          title="Missed Check-Ins"
          value={analytics?.missed_check_in_count ?? 0}
          subtitle="Past grace window"
          icon={ShieldAlert}
          accent={
            (analytics?.missed_check_in_count ?? 0) > 0 ? "rose" : "amber"
          }
          loading={loading}
        />
        <MetricCard
          title="Drivers on Break"
          value={analytics?.drivers_on_break_count ?? 0}
          subtitle={`${analytics?.completed_count ?? 0} completed shifts`}
          icon={Coffee}
          accent="amber"
          loading={loading}
        />
      </section>

      {/* Filter & Horizon Controls + Coverage Chart */}
      <section className="mt-6 grid gap-5 lg:grid-cols-3">
        <div className="panel-surface rounded-xl p-5 lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Shift Coverage & Check-In Breakdown
              </h2>
              <p className="text-xs text-slate-400">
                Assigned staffing coverage (%) vs required drivers
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {(["DAY", "WEEK", "ALL"] as ViewHorizon[]).map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setViewHorizon(h)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                    viewHorizon === h
                      ? "bg-blue-500/20 text-blue-300 border border-blue-500/40"
                      : "bg-slate-900/70 text-slate-400 border border-slate-800 hover:text-slate-200"
                  }`}
                >
                  {h === "DAY" ? "Daily" : h === "WEEK" ? "Weekly" : "All"}
                </button>
              ))}
            </div>
          </div>

          {chartData.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500">
              No shifts inside selected horizon to chart.
            </div>
          ) : (
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: "#94A3B8", fontSize: 11 }}
                    stroke="#334155"
                  />
                  <YAxis
                    domain={[0, 100]}
                    tick={{ fill: "#94A3B8", fontSize: 11 }}
                    stroke="#334155"
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0F172A",
                      borderColor: "#334155",
                      fontSize: "12px",
                      color: "#E2E8F0"
                    }}
                  />
                  <Bar
                    dataKey="coverage"
                    name="Coverage %"
                    fill="#38BDF8"
                    radius={[4, 4, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Filters & Quick Driver History Selector */}
        <div className="panel-surface flex flex-col justify-between rounded-xl p-5">
          <div className="space-y-4">
            <h2 className="text-sm font-semibold text-slate-100">
              Roster Filters & History
            </h2>

            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Shift Status
              </label>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-blue-500 focus:outline-none"
              >
                <option value="ALL">All Statuses</option>
                <option value="SCHEDULED">Scheduled</option>
                <option value="ACTIVE">Active</option>
                <option value="COMPLETED">Completed</option>
                <option value="CANCELLED">Cancelled</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Filter by Driver
              </label>
              <select
                value={driverFilter}
                onChange={(e) => setDriverFilter(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 focus:border-blue-500 focus:outline-none"
              >
                <option value="ALL">All Drivers ({drivers.length})</option>
                {drivers.map((d) => (
                  <option key={d.driver_id} value={d.driver_id}>
                    {d.full_name} ({d.employee_code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="mt-4 border-t border-slate-800 pt-3">
            <button
              type="button"
              disabled={driverFilter === "ALL"}
              onClick={() => void handleOpenDriverHistory(driverFilter)}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-900/90 px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-cyan-500/40 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <History className="h-3.5 w-3.5 text-cyan-400" />
              <span>
                {driverFilter === "ALL"
                  ? "Select Driver to Inspect History"
                  : "View Selected Driver History"}
              </span>
            </button>
          </div>
        </div>
      </section>

      {/* Shift Cards / Timeline List */}
      <section className="mt-6 space-y-4">
        {loading ? (
          <LoadingState rows={4} label="Loading scheduled shifts..." />
        ) : visibleShifts.length === 0 ? (
          <EmptyState
            title="No Shifts Scheduled in View"
            description="Create a new shift or broaden the Daily/Weekly filter horizon."
          />
        ) : (
          visibleShifts.map((shift) => {
            const activeAssignments = shift.assignments.filter(
              (a) => a.assignment_status !== "UNASSIGNED"
            );
            return (
              <div
                key={shift.shift_id}
                className="panel-surface rounded-xl p-5 transition hover:border-slate-700"
              >
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <h3 className="text-base font-semibold text-slate-100">
                        {shift.shift_name}
                      </h3>
                      <StatusBadge label={shift.status} mono />
                      {shift.missed_check_in_count > 0 && (
                        <StatusBadge
                          label={`${shift.missed_check_in_count} MISSED CHECK-IN`}
                          tone="danger"
                          mono
                        />
                      )}
                      {shift.vehicle_id && (
                        <span className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                          {shift.vehicle_id}
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
                      <span className="inline-flex items-center gap-1.5 font-mono">
                        <Clock className="h-3.5 w-3.5 text-cyan-400" />
                        {formatTimestampShort(shift.start_time)} →{" "}
                        {formatTimestampShort(shift.end_time)}
                      </span>
                      <span className="font-mono">
                        Coverage: {shift.assigned_count}/{shift.required_drivers}{" "}
                        ({shift.coverage_pct}%)
                      </span>
                      {shift.required_qualification && (
                        <span className="font-mono text-amber-300">
                          Req: {shift.required_qualification}
                        </span>
                      )}
                    </div>

                    {shift.break_schedule.length > 0 && (
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {shift.break_schedule.map((brk) => (
                          <span
                            key={brk.break_id}
                            className="inline-flex items-center gap-1 rounded-md border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-200"
                          >
                            <Coffee className="h-3 w-3" />
                            {brk.label}: {formatTimestampShort(brk.start_time)}–
                            {formatTimestampShort(brk.end_time)}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {(shift.status === "SCHEDULED" ||
                      shift.status === "ACTIVE") && (
                      <button
                        type="button"
                        onClick={() => {
                          setAssignTargetShift(shift);
                          setAssignDriverId(drivers[0]?.driver_id || "");
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                      >
                        <UserPlus className="h-3.5 w-3.5" />
                        <span>Assign Driver</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => openEditModal(shift)}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-blue-500/40"
                    >
                      Edit Shift
                    </button>
                  </div>
                </div>

                {/* Assigned Driver Attendance Rows */}
                <div className="mt-4 border-t border-slate-800/80 pt-3">
                  {activeAssignments.length === 0 ? (
                    <p className="text-xs italic text-slate-500">
                      No drivers currently assigned to this shift.
                    </p>
                  ) : (
                    <div className="grid gap-2.5 md:grid-cols-2">
                      {activeAssignments.map((asgn) => (
                        <div
                          key={asgn.assignment_id}
                          className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                            asgn.missed_check_in
                              ? "border-rose-500/35 bg-rose-500/5"
                              : "border-slate-800 bg-slate-900/60"
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-slate-100">
                                {asgn.driver_name || asgn.driver_id}
                              </span>
                              <StatusBadge
                                label={
                                  asgn.missed_check_in
                                    ? "NOT CHECKED IN"
                                    : asgn.assignment_status
                                }
                                tone={
                                  asgn.missed_check_in
                                    ? "danger"
                                    : asgn.assignment_status === "CHECKED_IN"
                                      ? "success"
                                      : "info"
                                }
                                mono
                              />
                            </div>
                            <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                              {asgn.checked_in_at
                                ? `In: ${formatTimestampShort(asgn.checked_in_at)}`
                                : "Awaiting check-in"}
                              {asgn.checked_out_at
                                ? ` · Out: ${formatTimestampShort(asgn.checked_out_at)}`
                                : ""}
                            </p>
                          </div>

                          <div className="flex items-center gap-1.5">
                            {asgn.assignment_status === "ASSIGNED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  void checkInDriver(
                                    shift.shift_id,
                                    asgn.driver_id
                                  )
                                }
                                className="inline-flex items-center gap-1 rounded border border-emerald-500/35 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/25"
                              >
                                <LogIn className="h-3 w-3" />
                                <span>Check In</span>
                              </button>
                            )}
                            {asgn.assignment_status === "CHECKED_IN" && (
                              <button
                                type="button"
                                onClick={() =>
                                  void checkOutDriver(
                                    shift.shift_id,
                                    asgn.driver_id
                                  )
                                }
                                className="inline-flex items-center gap-1 rounded border border-amber-500/35 bg-amber-500/15 px-2 py-1 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25"
                              >
                                <LogOut className="h-3 w-3" />
                                <span>Check Out</span>
                              </button>
                            )}
                            {asgn.assignment_status === "ASSIGNED" && (
                              <button
                                type="button"
                                onClick={() =>
                                  void unassignDriver(
                                    shift.shift_id,
                                    asgn.driver_id
                                  )
                                }
                                title="Unassign driver"
                                className="inline-flex items-center rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-300 hover:border-rose-500/40 hover:text-rose-300"
                              >
                                <UserMinus className="h-3 w-3" />
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
      </section>

      {/* Create / Edit Shift Modal */}
      <ModalDialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingShift ? "Edit Shift Details" : "Schedule New Shift"}
        subtitle="Timezone-aware scheduling with break period validation and overlap detection"
        maxWidthClass="max-w-2xl"
      >
        <form onSubmit={(e) => void handleSaveShift(e)} className="space-y-4 p-5">
          {modalOverlapWarnings.length > 0 && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
              <p className="font-semibold">Overlap Conflict Warning:</p>
              <ul className="mt-1 list-disc pl-4">
                {modalOverlapWarnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs text-slate-300">
                Shift Name *
              </label>
              <input
                required
                value={shiftName}
                onChange={(e) => setShiftName(e.target.value)}
                placeholder="e.g., Intercity Corridor Day Shift"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Start Time (Local) *
              </label>
              <input
                type="datetime-local"
                required
                value={startLocal}
                onChange={(e) => setStartLocal(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                End Time (Local) *
              </label>
              <input
                type="datetime-local"
                required
                value={endLocal}
                onChange={(e) => setEndLocal(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Required Drivers
              </label>
              <input
                type="number"
                min={1}
                max={50}
                value={requiredDrivers}
                onChange={(e) =>
                  setRequiredDrivers(Math.max(1, Number(e.target.value) || 1))
                }
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Vehicle ID (Optional)
              </label>
              <input
                value={vehicleId}
                onChange={(e) => setVehicleId(e.target.value)}
                placeholder="e.g., TRK-204"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>

            {editingShift && (
              <div>
                <label className="mb-1 block text-xs text-slate-300">
                  Shift Status
                </label>
                <select
                  value={shiftStatusEdit}
                  onChange={(e) =>
                    setShiftStatusEdit(e.target.value as ScheduledShiftStatus)
                  }
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
                >
                  <option value="SCHEDULED">SCHEDULED</option>
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="COMPLETED">COMPLETED</option>
                  <option value="CANCELLED">CANCELLED</option>
                </select>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                Required Qualification (Optional)
              </label>
              <input
                value={requiredQual}
                onChange={(e) => setRequiredQual(e.target.value)}
                placeholder="e.g., HEAVY_TRUCK"
                className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
              />
            </div>
          </div>

          {/* Break Windows */}
          <div className="space-y-2 border-t border-slate-800 pt-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-300">
                Break Schedule
              </span>
              <button
                type="button"
                onClick={() =>
                  setBreaksDraft((prev) => [
                    ...prev,
                    {
                      label: "Scheduled Rest Break",
                      start_time: startLocal,
                      end_time: endLocal
                    }
                  ])
                }
                className="text-xs text-cyan-300 hover:underline"
              >
                + Add Break Period
              </button>
            </div>
            {breaksDraft.map((brk, idx) => (
              <div
                key={idx}
                className="grid gap-2 rounded-lg border border-slate-800 bg-slate-900/60 p-2.5 sm:grid-cols-3"
              >
                <input
                  value={brk.label}
                  onChange={(e) =>
                    setBreaksDraft((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, label: e.target.value } : item
                      )
                    )
                  }
                  placeholder="Label"
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                />
                <input
                  type="datetime-local"
                  value={brk.start_time}
                  onChange={(e) =>
                    setBreaksDraft((prev) =>
                      prev.map((item, i) =>
                        i === idx
                          ? { ...item, start_time: e.target.value }
                          : item
                      )
                    )
                  }
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                />
                <div className="flex gap-1.5">
                  <input
                    type="datetime-local"
                    value={brk.end_time}
                    onChange={(e) =>
                      setBreaksDraft((prev) =>
                        prev.map((item, i) =>
                          i === idx
                            ? { ...item, end_time: e.target.value }
                            : item
                        )
                      )
                    }
                    className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setBreaksDraft((prev) => prev.filter((_, i) => i !== idx))
                    }
                    className="rounded border border-slate-700 px-2 text-xs text-rose-300 hover:bg-rose-500/10"
                  >
                    ✕
                  </button>
                </div>
              </div>
            ))}
          </div>

          {!editingShift && drivers.length > 0 && (
            <div className="border-t border-slate-800 pt-3">
              <label className="mb-1.5 block text-xs font-medium text-slate-300">
                Assign Drivers
              </label>
              <div className="grid max-h-36 gap-1.5 overflow-y-auto sm:grid-cols-2">
                {drivers.map((d) => {
                  const checked = selectedDriverIds.includes(d.driver_id);
                  return (
                    <label
                      key={d.driver_id}
                      className="flex cursor-pointer items-center gap-2 rounded border border-slate-800 bg-slate-900/50 px-2.5 py-1.5 text-xs text-slate-200"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setSelectedDriverIds((prev) =>
                            checked
                              ? prev.filter((id) => id !== d.driver_id)
                              : [...prev, d.driver_id]
                          )
                        }
                      />
                      <span className="truncate">
                        {d.full_name} ({d.employee_code})
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs text-slate-300">Notes</label>
            <textarea
              rows={2}
              value={notesDraft}
              onChange={(e) => setNotesDraft(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2 border-t border-slate-800 pt-3">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg border border-blue-500/50 bg-blue-600/25 px-4 py-2 text-xs font-medium text-blue-100 hover:bg-blue-600/35 disabled:opacity-50"
            >
              {submitting
                ? "Saving..."
                : editingShift
                  ? "Save Changes"
                  : "Create Shift"}
            </button>
          </div>
        </form>
      </ModalDialog>

      {/* Assign Driver Modal */}
      <ModalDialog
        open={assignTargetShift !== null}
        onClose={() => setAssignTargetShift(null)}
        title="Assign Driver to Shift"
        subtitle={assignTargetShift?.shift_name}
      >
        <div className="space-y-4 p-5">
          {assignConflictWarning && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
              {assignConflictWarning}
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs text-slate-300">
              Select Driver
            </label>
            <select
              value={assignDriverId}
              onChange={(e) => setAssignDriverId(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100"
            >
              {drivers.map((d) => (
                <option key={d.driver_id} value={d.driver_id}>
                  {d.full_name} ({d.employee_code}) · {d.shift_status}
                </option>
              ))}
            </select>
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setAssignTargetShift(null)}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!assignDriverId || !assignTargetShift}
              onClick={async () => {
                if (!assignTargetShift || !assignDriverId) return;
                try {
                  await assignDriver(
                    assignTargetShift.shift_id,
                    assignDriverId
                  );
                  setAssignTargetShift(null);
                } catch {
                  // surfaced in actionError banner
                }
              }}
              className="rounded-lg border border-cyan-500/40 bg-cyan-600/20 px-4 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-600/30"
            >
              Confirm Assignment
            </button>
          </div>
        </div>
      </ModalDialog>

      {/* Driver Shift History Modal */}
      <ModalDialog
        open={historyDriverId !== null}
        onClose={() => setHistoryDriverId(null)}
        title="Driver Shift History"
        subtitle={`Driver ID: ${historyDriverId ?? ""}`}
        maxWidthClass="max-w-xl"
      >
        <div className="space-y-3 p-5">
          {historyLoading ? (
            <LoadingState rows={3} label="Loading driver shift history..." />
          ) : historyItems.length === 0 ? (
            <p className="text-xs text-slate-400">
              No shift records logged for this driver yet.
            </p>
          ) : (
            historyItems.map((shf) => (
              <div
                key={shf.shift_id}
                className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-100">
                    {shf.shift_name}
                  </span>
                  <StatusBadge label={shf.status} mono />
                </div>
                <p className="mt-1 font-mono text-[11px] text-slate-400">
                  {formatTimestampShort(shf.start_time)} →{" "}
                  {formatTimestampShort(shf.end_time)}
                </p>
              </div>
            ))
          )}
        </div>
      </ModalDialog>
    </div>
  );
}
