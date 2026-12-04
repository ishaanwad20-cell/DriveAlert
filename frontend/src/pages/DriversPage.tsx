import { useMemo, useState } from "react";
import {
  CheckCircle2,
  Edit3,
  Eye,
  Link2,
  Plus,
  RefreshCw,
  Search
} from "lucide-react";

import { DataTable, type TableColumn } from "../components/DataTable";
import { PageHeader } from "../components/PageHeader";
import { PaginationControls } from "../components/PaginationControls";
import { StatusBadge } from "../components/StatusBadge";
import { DeviceAssignmentModal } from "../components/devices/DeviceAssignmentModal";
import { DriverFormModal } from "../components/drivers/DriverFormModal";
import { DriverProfileDrawer } from "../components/drivers/DriverProfileDrawer";
import { useDrivers } from "../hooks/useDrivers";
import type { DriverResponse, ShiftStatus } from "../types/api";
import { formatRelativeTime, formatTimestampShort } from "../utils/formatters";

const SHIFT_FILTERS: Array<ShiftStatus | "ALL"> = [
  "ALL",
  "DRIVING",
  "ON_DUTY",
  "BREAK",
  "OFF_DUTY"
];

export function DriversPage() {
  const [shiftFilter, setShiftFilter] = useState<ShiftStatus | "ALL">("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [formOpen, setFormOpen] = useState<boolean>(false);
  const [formMode, setFormMode] = useState<"create" | "edit">("create");
  const [editingDriver, setEditingDriver] = useState<DriverResponse | null>(
    null
  );
  const [profileDriverId, setProfileDriverId] = useState<string | null>(null);
  const [assigningDriver, setAssigningDriver] = useState<DriverResponse | null>(
    null
  );
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  const {
    drivers,
    allDevices,
    devicesByDriver,
    activeSessionByDriver,
    activeSessions,
    total,
    page,
    pageSize,
    setPage,
    setPageSize,
    loading,
    error,
    refetch,
    saveNewDriver,
    saveDriverEdits,
    assignDevice
  } = useDrivers(shiftFilter);

  const filteredDrivers = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) {
      return drivers;
    }
    return drivers.filter((driver) =>
      [
        driver.full_name,
        driver.employee_code,
        driver.driver_id,
        driver.vehicle_id || ""
      ]
        .join(" ")
        .toLowerCase()
        .includes(query)
    );
  }, [drivers, searchQuery]);

  function openCreateModal() {
    setFormMode("create");
    setEditingDriver(null);
    setFormOpen(true);
  }

  function openEditModal(driver: DriverResponse) {
    setFormMode("edit");
    setEditingDriver(driver);
    setFormOpen(true);
  }

  const columns: TableColumn<DriverResponse>[] = [
    {
      key: "driver",
      header: "Driver",
      render: (driver) => (
        <div>
          <button
            type="button"
            onClick={() => setProfileDriverId(driver.driver_id)}
            className="text-left font-medium text-slate-100 transition hover:text-cyan-300"
          >
            {driver.full_name}
          </button>
          <p className="font-mono text-xs text-slate-400">
            {driver.employee_code} · {driver.driver_id}
          </p>
        </div>
      )
    },
    {
      key: "assigned_device",
      header: "Assigned Device",
      render: (driver) => {
        const assigned = devicesByDriver[driver.driver_id] ?? [];
        if (assigned.length === 0) {
          return <span className="text-xs text-slate-500">Unassigned</span>;
        }
        return (
          <div className="space-y-1">
            {assigned.slice(0, 2).map((dev) => (
              <div key={dev.device_id} className="flex items-center gap-1.5">
                <span className="font-mono text-xs text-slate-200">
                  {dev.device_id}
                </span>
                <StatusBadge label={dev.connection_status} />
              </div>
            ))}
            {assigned.length > 2 && (
              <span className="font-mono text-[11px] text-slate-400">
                +{assigned.length - 2} more
              </span>
            )}
          </div>
        );
      }
    },
    {
      key: "shift",
      header: "Shift Status",
      render: (driver) => <StatusBadge label={driver.shift_status} />
    },
    {
      key: "session",
      header: "Current Session",
      render: (driver) => {
        const sess = activeSessionByDriver[driver.driver_id];
        if (!sess) {
          return <span className="text-xs text-slate-500">No active session</span>;
        }
        return (
          <div>
            <StatusBadge label={sess.status} />
            <p className="mt-0.5 font-mono text-[11px] text-slate-400">
              {sess.session_id}
            </p>
          </div>
        );
      }
    },
    {
      key: "monitoring",
      header: "Latest Monitoring",
      render: (driver) => (
        <StatusBadge label={driver.current_monitoring_state} mono />
      )
    },
    {
      key: "updated",
      header: "Last Activity",
      render: (driver) => (
        <div className="font-mono text-xs tabular-nums">
          <p className="text-slate-200">{formatRelativeTime(driver.updated_at)}</p>
          <p className="text-[11px] text-slate-500">
            {formatTimestampShort(driver.updated_at)}
          </p>
        </div>
      )
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (driver) => (
        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setProfileDriverId(driver.driver_id)}
            title="Inspect driver profile"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 transition hover:border-blue-500/50 hover:text-white"
          >
            <Eye className="h-3.5 w-3.5" />
            <span>Profile</span>
          </button>
          <button
            type="button"
            onClick={() => openEditModal(driver)}
            title="Edit driver profile"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 transition hover:border-blue-500/50 hover:text-white"
          >
            <Edit3 className="h-3.5 w-3.5" />
            <span>Edit</span>
          </button>
          <button
            type="button"
            onClick={() => setAssigningDriver(driver)}
            title="Assign or change device"
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 transition hover:border-cyan-500/50 hover:text-cyan-200"
          >
            <Link2 className="h-3.5 w-3.5" />
            <span>Assign</span>
          </button>
        </div>
      )
    }
  ];

  return (
    <div>
      <PageHeader
        title="Driver Management"
        description={`Manage fleet drivers (${total} total), inspect session & alert profiles, and bind monitoring devices via Module 9 APIs.`}
        sourceLabel={error ? undefined : "LIVE API"}
        actions={
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => void refetch()}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-900/80 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-blue-500/50 hover:text-white"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>

            <button
              type="button"
              onClick={openCreateModal}
              disabled={Boolean(error)}
              className="inline-flex items-center gap-2 rounded-lg border border-blue-500/50 bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>New Driver</span>
            </button>
          </div>
        }
      />

      {bannerMessage && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-xl border border-emerald-500/35 bg-emerald-950/25 px-4 py-2.5 text-xs text-emerald-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            <span>{bannerMessage}</span>
          </div>
          <button
            type="button"
            onClick={() => setBannerMessage(null)}
            className="text-emerald-300 hover:text-white"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative w-full sm:max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search page by name, code, ID, vehicle..."
            className="w-full rounded-lg border border-slate-800 bg-slate-900/70 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 focus:border-blue-500/60 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {SHIFT_FILTERS.map((status) => (
            <button
              key={status}
              type="button"
              onClick={() => setShiftFilter(status)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                shiftFilter === status
                  ? "border-blue-500/40 bg-blue-500/15 text-blue-200"
                  : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
              }`}
            >
              {status.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={filteredDrivers}
        rowKey={(d) => d.driver_id}
        loading={loading}
        error={error}
        isDemo={false}
        onRetry={() => void refetch()}
        loadingLabel="Fetching registered drivers from Module 9..."
        emptyTitle="No Drivers Found"
        emptyDescription="No registered drivers match the active backend filter or page search."
      />

      {!loading && !error && total > 0 && (
        <PaginationControls
          total={total}
          page={page}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={setPageSize}
        />
      )}

      <DriverFormModal
        open={formOpen}
        mode={formMode}
        initialDriver={editingDriver}
        onClose={() => setFormOpen(false)}
        onCreate={async (payload) => {
          const created = await saveNewDriver(payload);
          setBannerMessage(
            `Driver ${created.full_name} (${created.employee_code}) registered.`
          );
          return created;
        }}
        onEdit={async (driverId, payload) => {
          const updated = await saveDriverEdits(driverId, payload);
          setBannerMessage(`Updated driver ${updated.full_name}.`);
          return updated;
        }}
      />

      <DriverProfileDrawer
        driverId={profileDriverId}
        onClose={() => setProfileDriverId(null)}
        onEditDriver={(drv) => {
          setProfileDriverId(null);
          openEditModal(drv);
        }}
        onAssignDeviceForDriver={(drv) => {
          setProfileDriverId(null);
          setAssigningDriver(drv);
        }}
      />

      <DeviceAssignmentModal
        open={assigningDriver !== null}
        targetDriver={assigningDriver}
        allDevices={allDevices}
        allDrivers={drivers}
        activeSessions={activeSessions}
        onClose={() => setAssigningDriver(null)}
        onAssign={async (deviceId, driverId) => {
          const updated = await assignDevice(deviceId, driverId);
          setBannerMessage(
            driverId
              ? `Assigned device ${updated.device_id} to ${driverId}.`
              : `Unassigned device ${updated.device_id}.`
          );
          return updated;
        }}
      />
    </div>
  );
}
