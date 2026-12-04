import { useMemo, useState } from "react";
import {
  Battery,
  CheckCircle2,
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
import { DeviceDetailDrawer } from "../components/devices/DeviceDetailDrawer";
import { DeviceRegisterModal } from "../components/devices/DeviceRegisterModal";
import { useDevices } from "../hooks/useDevices";
import type { ConnectionStatus, DeviceResponse } from "../types/api";
import { formatRelativeTime } from "../utils/formatters";

const CONNECTION_FILTERS: Array<ConnectionStatus | "ALL"> = [
  "ALL",
  "CONNECTED",
  "RECONNECTING",
  "DISCONNECTED",
  "ERROR"
];

export function DevicesPage() {
  const [connectionFilter, setConnectionFilter] = useState<
    ConnectionStatus | "ALL"
  >("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [registerOpen, setRegisterOpen] = useState<boolean>(false);
  const [detailDeviceId, setDetailDeviceId] = useState<string | null>(null);
  const [assignTargetDevice, setAssignTargetDevice] =
    useState<DeviceResponse | null>(null);
  const [bannerMessage, setBannerMessage] = useState<string | null>(null);

  const {
    devices,
    allDevices,
    drivers,
    driverLookup,
    activeSessions,
    total,
    page,
    pageSize,
    setPage,
    setPageSize,
    loading,
    error,
    refetch,
    registerDeviceAction,
    assignDriverAction
  } = useDevices(connectionFilter);

  const filteredDevices = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    if (!query) {
      return devices;
    }
    return devices.filter((device) => {
      const assigned = device.assigned_driver_id
        ? driverLookup[device.assigned_driver_id]?.full_name || ""
        : "";
      return [
        device.device_id,
        device.device_type,
        device.firmware_version,
        device.transport,
        device.assigned_driver_id || "",
        assigned
      ]
        .join(" ")
        .toLowerCase()
        .includes(query);
    });
  }, [devices, driverLookup, searchQuery]);

  const columns: TableColumn<DeviceResponse>[] = [
    {
      key: "device",
      header: "Device ID & Type",
      render: (device) => (
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setDetailDeviceId(device.device_id)}
              className="font-mono text-xs font-semibold text-slate-100 transition hover:text-cyan-300"
            >
              {device.device_id}
            </button>
            <StatusBadge
              label={device.is_simulated ? "SIMULATED" : "PHYSICAL"}
              tone={device.is_simulated ? "demo" : "neutral"}
              showDot={false}
              mono
            />
          </div>
          <p className="mt-0.5 font-mono text-[11px] text-slate-400">
            {device.device_type} · fw {device.firmware_version} ·{" "}
            {device.transport}
          </p>
        </div>
      )
    },
    {
      key: "connectivity",
      header: "Connection",
      render: (device) => <StatusBadge label={device.connection_status} />
    },
    {
      key: "assigned_driver",
      header: "Assigned Driver",
      render: (device) => {
        if (!device.assigned_driver_id) {
          return <span className="text-xs text-slate-500">Unassigned</span>;
        }
        const driver = driverLookup[device.assigned_driver_id];
        return (
          <div>
            <p className="text-xs font-medium text-slate-200">
              {driver ? driver.full_name : device.assigned_driver_id}
            </p>
            <p className="font-mono text-[11px] text-slate-400">
              {driver ? driver.employee_code : "Driver ID"}
            </p>
          </div>
        );
      }
    },
    {
      key: "ecg_lead",
      header: "ECG Lead",
      render: (device) => (
        <StatusBadge
          label={device.lead_off_active ? "LEAD OFF" : "ECG LINK OK"}
          tone={device.lead_off_active ? "warning" : "success"}
          mono
        />
      )
    },
    {
      key: "battery",
      header: "Battery",
      render: (device) => (
        <span className="inline-flex items-center gap-1 font-mono text-xs text-slate-300 tabular-nums">
          <Battery className="h-3.5 w-3.5 text-slate-400" />
          {device.battery_percent !== null
            ? `${device.battery_percent.toFixed(0)}%`
            : "N/A"}
        </span>
      )
    },
    {
      key: "last_seen",
      header: "Last Seen",
      render: (device) => (
        <span className="font-mono text-xs text-slate-300 tabular-nums">
          {formatRelativeTime(device.last_seen)}
        </span>
      )
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (device) => (
        <div className="inline-flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setDetailDeviceId(device.device_id)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 transition hover:border-blue-500/50 hover:text-white"
          >
            <Eye className="h-3.5 w-3.5" />
            <span>Details</span>
          </button>
          <button
            type="button"
            onClick={() => setAssignTargetDevice(device)}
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
        title="Device Management"
        description={`Inventory of registered DriveAlert hardware and simulated nodes (${total} total) synced with Module 9 /api/devices.`}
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
              onClick={() => setRegisterOpen(true)}
              disabled={Boolean(error)}
              className="inline-flex items-center gap-2 rounded-lg border border-blue-500/50 bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Register Device</span>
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
            placeholder="Search page by device ID, driver, transport..."
            className="w-full rounded-lg border border-slate-800 bg-slate-900/70 py-2 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 focus:border-blue-500/60 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {CONNECTION_FILTERS.map((status) => (
            <button
              key={status}
              type="button"
              onClick={() => setConnectionFilter(status)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                connectionFilter === status
                  ? "border-blue-500/40 bg-blue-500/15 text-blue-200"
                  : "border-slate-800 bg-slate-900/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
              }`}
            >
              {status}
            </button>
          ))}
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={filteredDevices}
        rowKey={(d) => d.device_id}
        loading={loading}
        error={error}
        isDemo={false}
        onRetry={() => void refetch()}
        loadingLabel="Fetching device inventory from Module 9..."
        emptyTitle="No Devices Found"
        emptyDescription="No monitoring units match the selected connectivity filter or page search."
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

      <DeviceRegisterModal
        open={registerOpen}
        drivers={drivers}
        onClose={() => setRegisterOpen(false)}
        onRegister={async (payload) => {
          const registered = await registerDeviceAction(payload);
          setBannerMessage(
            `Device ${registered.device_id} (${registered.device_type}) registered.`
          );
          return registered;
        }}
      />

      <DeviceDetailDrawer
        deviceId={detailDeviceId}
        driverLookup={driverLookup}
        onClose={() => setDetailDeviceId(null)}
        onOpenAssignModal={(dev) => {
          setDetailDeviceId(null);
          setAssignTargetDevice(dev);
        }}
      />

      <DeviceAssignmentModal
        open={assignTargetDevice !== null}
        targetDevice={assignTargetDevice}
        allDevices={allDevices}
        allDrivers={drivers}
        activeSessions={activeSessions}
        onClose={() => setAssignTargetDevice(null)}
        onAssign={async (deviceId, driverId) => {
          const updated = await assignDriverAction(deviceId, driverId);
          setBannerMessage(
            driverId
              ? `Assigned device ${updated.device_id} to ${driverId}.`
              : `Cleared driver assignment on ${updated.device_id}.`
          );
          return updated;
        }}
      />
    </div>
  );
}
