import { useEffect, useState, type FormEvent } from "react";

import type {
  ConnectionStatus,
  DeviceRegisterPayload,
  DeviceResponse,
  DeviceType,
  DriverResponse
} from "../../types/api";
import {
  validateDeviceRegisterForm,
  type DeviceRegisterFormValues
} from "../../utils/managementValidation";
import { ModalDialog } from "../ModalDialog";

interface DeviceRegisterModalProps {
  open: boolean;
  drivers: DriverResponse[];
  onClose: () => void;
  onRegister: (payload: DeviceRegisterPayload) => Promise<DeviceResponse>;
}

const DEVICE_TYPES: DeviceType[] = ["SIMULATED", "ESP32", "DESKTOP_PROTOTYPE"];
const INITIAL_CONN_OPTIONS: ConnectionStatus[] = [
  "DISCONNECTED",
  "CONNECTED"
];

export function DeviceRegisterModal({
  open,
  drivers,
  onClose,
  onRegister
}: DeviceRegisterModalProps) {
  const [values, setValues] = useState<DeviceRegisterFormValues>({
    device_id: "",
    device_type: "SIMULATED",
    firmware_version: "0.9.0",
    transport: "http",
    assigned_driver_id: "",
    connection_status: "DISCONNECTED",
    is_simulated: true,
    battery_percent: "",
    battery_voltage: ""
  });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (!open) return;
    setFieldErrors({});
    setSubmitError(null);
    setValues({
      device_id: "",
      device_type: "SIMULATED",
      firmware_version: "0.9.0",
      transport: "http",
      assigned_driver_id: "",
      connection_status: "DISCONNECTED",
      is_simulated: true,
      battery_percent: "",
      battery_voltage: ""
    });
  }, [open]);

  function handleDeviceTypeChange(nextType: DeviceType) {
    setValues((prev) => ({
      ...prev,
      device_type: nextType,
      is_simulated: nextType === "SIMULATED"
    }));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;

    const errors = validateDeviceRegisterForm(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setSubmitting(true);
    setSubmitError(null);

    try {
      await onRegister({
        device_id: values.device_id.trim(),
        device_type: values.device_type as DeviceType,
        firmware_version: values.firmware_version.trim() || "0.1.0",
        transport: values.transport.trim() || "http",
        assigned_driver_id: values.assigned_driver_id || null,
        connection_status: values.connection_status as ConnectionStatus,
        is_simulated: values.is_simulated,
        battery_percent:
          values.battery_percent.trim() !== ""
            ? Number(values.battery_percent)
            : null,
        battery_voltage:
          values.battery_voltage.trim() !== ""
            ? Number(values.battery_voltage)
            : null
      });
      onClose();
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Failed to register device"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title="Register Monitoring Device"
      subtitle="Registers or refreshes a device record via POST /api/devices/register."
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        {submitError && (
          <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
            {submitError}
          </div>
        )}

        <div>
          <label
            htmlFor="reg-device-id"
            className="block text-xs font-medium text-slate-300"
          >
            Device ID <span className="text-rose-400">*</span>
          </label>
          <input
            id="reg-device-id"
            type="text"
            value={values.device_id}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, device_id: e.target.value }))
            }
            placeholder="e.g., esp32_cam_01 or sim_dev_manual_01"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
          />
          {fieldErrors.device_id && (
            <p className="mt-1 text-xs text-rose-300">{fieldErrors.device_id}</p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="reg-device-type"
              className="block text-xs font-medium text-slate-300"
            >
              Device Type
            </label>
            <select
              id="reg-device-type"
              value={values.device_type}
              onChange={(e) =>
                handleDeviceTypeChange(e.target.value as DeviceType)
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            >
              {DEVICE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="reg-conn-status"
              className="block text-xs font-medium text-slate-300"
            >
              Initial Connection Status
            </label>
            <select
              id="reg-conn-status"
              value={values.connection_status}
              onChange={(e) =>
                setValues((prev) => ({
                  ...prev,
                  connection_status: e.target.value
                }))
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            >
              {INITIAL_CONN_OPTIONS.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <p className="mt-1 text-[11px] text-slate-500">
              Registered units default to DISCONNECTED until a live heartbeat
              arrives.
            </p>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="reg-firmware"
              className="block text-xs font-medium text-slate-300"
            >
              Firmware Version
            </label>
            <input
              id="reg-firmware"
              type="text"
              value={values.firmware_version}
              onChange={(e) =>
                setValues((prev) => ({
                  ...prev,
                  firmware_version: e.target.value
                }))
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
            {fieldErrors.firmware_version && (
              <p className="mt-1 text-xs text-rose-300">
                {fieldErrors.firmware_version}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="reg-transport"
              className="block text-xs font-medium text-slate-300"
            >
              Transport
            </label>
            <input
              id="reg-transport"
              type="text"
              value={values.transport}
              onChange={(e) =>
                setValues((prev) => ({ ...prev, transport: e.target.value }))
              }
              placeholder="http or serial:///dev/cu..."
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
            {fieldErrors.transport && (
              <p className="mt-1 text-xs text-rose-300">
                {fieldErrors.transport}
              </p>
            )}
          </div>
        </div>

        <div>
          <label
            htmlFor="reg-driver"
            className="block text-xs font-medium text-slate-300"
          >
            Assign Driver (Optional)
          </label>
          <select
            id="reg-driver"
            value={values.assigned_driver_id}
            onChange={(e) =>
              setValues((prev) => ({
                ...prev,
                assigned_driver_id: e.target.value
              }))
            }
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
          >
            <option value="">Unassigned</option>
            {drivers.map((drv) => (
              <option key={drv.driver_id} value={drv.driver_id}>
                {drv.full_name} ({drv.employee_code})
              </option>
            ))}
          </select>
        </div>

        <label className="flex items-center gap-2.5 rounded-lg border border-slate-800 bg-slate-900/50 px-3.5 py-2.5 text-xs text-slate-300">
          <input
            type="checkbox"
            checked={values.is_simulated}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, is_simulated: e.target.checked }))
            }
            className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
          />
          <span>
            Mark as <strong className="text-cyan-300">SIMULATED</strong> device
            (never treat simulated streams as physical hardware)
          </span>
        </label>

        <div className="flex items-center justify-end gap-2.5 border-t border-slate-800 pt-4">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-xs font-medium text-slate-300 transition hover:text-white disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg border border-blue-500/50 bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-blue-500 disabled:opacity-50"
          >
            {submitting ? "Registering..." : "Register Device"}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
