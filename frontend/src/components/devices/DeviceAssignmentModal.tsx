import { useEffect, useState, type FormEvent } from "react";

import type {
  DeviceResponse,
  DriverResponse,
  SessionResponse
} from "../../types/api";
import { evaluateAssignmentChange } from "../../utils/managementValidation";
import { ConfirmDialog, ModalDialog } from "../ModalDialog";
import { StatusBadge } from "../StatusBadge";

interface DeviceAssignmentModalProps {
  open: boolean;
  /** Either pass a fixed device (choose driver) OR a fixed driver (choose device). */
  targetDevice?: DeviceResponse | null;
  targetDriver?: DriverResponse | null;
  allDevices: DeviceResponse[];
  allDrivers: DriverResponse[];
  activeSessions: SessionResponse[];
  onClose: () => void;
  onAssign: (
    deviceId: string,
    driverId: string | null
  ) => Promise<DeviceResponse>;
}

export function DeviceAssignmentModal({
  open,
  targetDevice,
  targetDriver,
  allDevices,
  allDrivers,
  activeSessions,
  onClose,
  onAssign
}: DeviceAssignmentModalProps) {
  const [selectedDeviceId, setSelectedDeviceId] = useState<string>("");
  const [selectedDriverId, setSelectedDriverId] = useState<string>("");
  const [confirmMessage, setConfirmMessage] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (!open) return;
    setConfirmMessage(null);
    setSubmitError(null);
    if (targetDevice) {
      setSelectedDeviceId(targetDevice.device_id);
      setSelectedDriverId(targetDevice.assigned_driver_id ?? "");
    } else if (targetDriver) {
      setSelectedDriverId(targetDriver.driver_id);
      const alreadyAssigned = allDevices.find(
        (d) => d.assigned_driver_id === targetDriver.driver_id
      );
      setSelectedDeviceId(alreadyAssigned?.device_id ?? allDevices[0]?.device_id ?? "");
    }
  }, [open, targetDevice, targetDriver, allDevices]);

  const activeDevice =
    targetDevice ??
    allDevices.find((d) => d.device_id === selectedDeviceId) ??
    null;

  async function executeAssignment() {
    if (!activeDevice || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      await onAssign(activeDevice.device_id, selectedDriverId || null);
      setConfirmMessage(null);
      onClose();
    } catch (err) {
      setConfirmMessage(null);
      setSubmitError(
        err instanceof Error ? err.message : "Failed to update assignment"
      );
    } finally {
      setSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!activeDevice || submitting) return;

    const normalizedDriverId = selectedDriverId || null;
    if (activeDevice.assigned_driver_id === normalizedDriverId) {
      onClose();
      return;
    }

    const check = evaluateAssignmentChange({
      device: activeDevice,
      targetDriverId: normalizedDriverId,
      allDevices,
      activeSessions
    });

    if (check.requiresConfirmation && check.reason) {
      setConfirmMessage(check.reason);
      return;
    }

    void executeAssignment();
  }

  return (
    <>
      <ModalDialog
        open={open}
        onClose={onClose}
        title="Device Assignment"
        subtitle="Binds or unbinds a monitoring unit via PATCH /api/devices/{device_id}/assignment."
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          {submitError && (
            <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
              {submitError}
            </div>
          )}

          {targetDevice ? (
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-slate-100">
                  {targetDevice.device_id}
                </span>
                <div className="flex items-center gap-1.5">
                  <StatusBadge
                    label={targetDevice.is_simulated ? "SIMULATED" : "PHYSICAL"}
                    tone={targetDevice.is_simulated ? "demo" : "neutral"}
                    showDot={false}
                    mono
                  />
                  <StatusBadge label={targetDevice.connection_status} />
                </div>
              </div>
              <p className="mt-1.5 text-slate-400">
                Current assignment:{" "}
                <span className="font-mono text-slate-200">
                  {targetDevice.assigned_driver_id || "Unassigned"}
                </span>
              </p>
            </div>
          ) : (
            <div>
              <label
                htmlFor="assign-device-select"
                className="block text-xs font-medium text-slate-300"
              >
                Select Monitoring Device
              </label>
              <select
                id="assign-device-select"
                value={selectedDeviceId}
                onChange={(e) => setSelectedDeviceId(e.target.value)}
                disabled={allDevices.length === 0}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-xs text-slate-100 focus:border-blue-500 focus:outline-none"
              >
                {allDevices.length === 0 ? (
                  <option value="">No registered devices available</option>
                ) : (
                  allDevices.map((dev) => (
                    <option key={dev.device_id} value={dev.device_id}>
                      {dev.device_id} ({dev.device_type} ·{" "}
                      {dev.assigned_driver_id
                        ? `Assigned: ${dev.assigned_driver_id}`
                        : "Unassigned"}
                      )
                    </option>
                  ))
                )}
              </select>
            </div>
          )}

          <div>
            <label
              htmlFor="assign-driver-select"
              className="block text-xs font-medium text-slate-300"
            >
              Assigned Driver
            </label>
            <select
              id="assign-driver-select"
              value={selectedDriverId}
              onChange={(e) => setSelectedDriverId(e.target.value)}
              disabled={Boolean(targetDriver)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
            >
              <option value="">Unassigned (clear device assignment)</option>
              {allDrivers.map((drv) => (
                <option key={drv.driver_id} value={drv.driver_id}>
                  {drv.full_name} ({drv.employee_code})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-4">
            {activeDevice?.assigned_driver_id && !targetDriver ? (
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  const check = evaluateAssignmentChange({
                    device: activeDevice,
                    targetDriverId: null,
                    allDevices,
                    activeSessions
                  });
                  setSelectedDriverId("");
                  if (check.requiresConfirmation && check.reason) {
                    setConfirmMessage(check.reason);
                  }
                }}
                className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-200 transition hover:bg-rose-500/20"
              >
                Unassign Current Driver
              </button>
            ) : (
              <span />
            )}

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={onClose}
                disabled={submitting}
                className="rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:text-white"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting || !activeDevice}
                className="rounded-lg border border-blue-500/50 bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:opacity-50"
              >
                {submitting ? "Updating..." : "Save Assignment"}
              </button>
            </div>
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={confirmMessage !== null}
        title="Confirm Assignment Change"
        message={confirmMessage || ""}
        confirmLabel="Confirm Assignment"
        tone="warning"
        busy={submitting}
        onCancel={() => setConfirmMessage(null)}
        onConfirm={() => void executeAssignment()}
      />
    </>
  );
}
