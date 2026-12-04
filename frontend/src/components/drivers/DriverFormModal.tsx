import { useEffect, useState, type FormEvent } from "react";

import type {
  DriverCreatePayload,
  DriverResponse,
  DriverUpdatePayload,
  ShiftStatus
} from "../../types/api";
import {
  validateDriverForm,
  type DriverFormValues
} from "../../utils/managementValidation";
import { ModalDialog } from "../ModalDialog";

interface DriverFormModalProps {
  open: boolean;
  mode: "create" | "edit";
  initialDriver?: DriverResponse | null;
  onClose: () => void;
  onCreate: (payload: DriverCreatePayload) => Promise<DriverResponse>;
  onEdit: (
    driverId: string,
    payload: DriverUpdatePayload
  ) => Promise<DriverResponse>;
}

const SHIFT_OPTIONS: ShiftStatus[] = [
  "OFF_DUTY",
  "ON_DUTY",
  "DRIVING",
  "BREAK"
];

export function DriverFormModal({
  open,
  mode,
  initialDriver,
  onClose,
  onCreate,
  onEdit
}: DriverFormModalProps) {
  const [values, setValues] = useState<DriverFormValues>({
    driver_id: "",
    full_name: "",
    employee_code: "",
    phone: "",
    vehicle_id: "",
    shift_status: "OFF_DUTY"
  });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (!open) return;
    setFieldErrors({});
    setSubmitError(null);
    if (mode === "edit" && initialDriver) {
      setValues({
        driver_id: initialDriver.driver_id,
        full_name: initialDriver.full_name,
        employee_code: initialDriver.employee_code,
        phone: initialDriver.phone ?? "",
        vehicle_id: initialDriver.vehicle_id ?? "",
        shift_status: initialDriver.shift_status
      });
    } else {
      setValues({
        driver_id: "",
        full_name: "",
        employee_code: "",
        phone: "",
        vehicle_id: "",
        shift_status: "OFF_DUTY"
      });
    }
  }, [open, mode, initialDriver]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (submitting) return;

    const errors = validateDriverForm(values, mode);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setSubmitting(true);
    setSubmitError(null);

    try {
      if (mode === "create") {
        await onCreate({
          driver_id: values.driver_id.trim() || null,
          full_name: values.full_name.trim(),
          employee_code: values.employee_code.trim(),
          phone: values.phone.trim() || null,
          vehicle_id: values.vehicle_id.trim() || null,
          shift_status: values.shift_status as ShiftStatus
        });
      } else if (initialDriver) {
        await onEdit(initialDriver.driver_id, {
          full_name: values.full_name.trim(),
          phone: values.phone.trim() || null,
          vehicle_id: values.vehicle_id.trim() || null,
          shift_status: values.shift_status as ShiftStatus
        });
      }
      onClose();
    } catch (err) {
      setSubmitError(
        err instanceof Error ? err.message : "Failed to save driver record"
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <ModalDialog
      open={open}
      onClose={onClose}
      title={mode === "create" ? "Register New Driver" : "Edit Driver Profile"}
      subtitle={
        mode === "create"
          ? "Creates a driver record via POST /api/drivers."
          : `Updates ${initialDriver?.driver_id ?? ""} via PATCH /api/drivers/{driver_id}.`
      }
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        {submitError && (
          <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3.5 py-2.5 text-xs text-rose-200">
            {submitError}
          </div>
        )}

        <div>
          <label
            htmlFor="driver-full-name"
            className="block text-xs font-medium text-slate-300"
          >
            Full Name <span className="text-rose-400">*</span>
          </label>
          <input
            id="driver-full-name"
            type="text"
            value={values.full_name}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, full_name: e.target.value }))
            }
            placeholder="e.g., Aarav Mehta"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
          />
          {fieldErrors.full_name && (
            <p className="mt-1 text-xs text-rose-300">{fieldErrors.full_name}</p>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="driver-employee-code"
              className="block text-xs font-medium text-slate-300"
            >
              Employee Code <span className="text-rose-400">*</span>
            </label>
            <input
              id="driver-employee-code"
              type="text"
              disabled={mode === "edit"}
              value={values.employee_code}
              onChange={(e) =>
                setValues((prev) => ({
                  ...prev,
                  employee_code: e.target.value
                }))
              }
              placeholder="e.g., EMP-101"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
            />
            {mode === "edit" && (
              <p className="mt-1 text-[11px] text-slate-500">
                Employee code is immutable in backend DriverUpdate schema.
              </p>
            )}
            {fieldErrors.employee_code && (
              <p className="mt-1 text-xs text-rose-300">
                {fieldErrors.employee_code}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="driver-custom-id"
              className="block text-xs font-medium text-slate-300"
            >
              Driver ID {mode === "create" ? "(Optional)" : "(Read-only)"}
            </label>
            <input
              id="driver-custom-id"
              type="text"
              disabled={mode === "edit"}
              value={values.driver_id}
              onChange={(e) =>
                setValues((prev) => ({ ...prev, driver_id: e.target.value }))
              }
              placeholder="Auto-generated if blank"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none disabled:cursor-not-allowed disabled:opacity-50"
            />
            {fieldErrors.driver_id && (
              <p className="mt-1 text-xs text-rose-300">
                {fieldErrors.driver_id}
              </p>
            )}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="driver-vehicle"
              className="block text-xs font-medium text-slate-300"
            >
              Vehicle ID
            </label>
            <input
              id="driver-vehicle"
              type="text"
              value={values.vehicle_id}
              onChange={(e) =>
                setValues((prev) => ({ ...prev, vehicle_id: e.target.value }))
              }
              placeholder="e.g., MH-12-TRK-01"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
            {fieldErrors.vehicle_id && (
              <p className="mt-1 text-xs text-rose-300">
                {fieldErrors.vehicle_id}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="driver-phone"
              className="block text-xs font-medium text-slate-300"
            >
              Phone Number
            </label>
            <input
              id="driver-phone"
              type="text"
              value={values.phone}
              onChange={(e) =>
                setValues((prev) => ({ ...prev, phone: e.target.value }))
              }
              placeholder="+91-90000-00001"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 font-mono text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            />
            {fieldErrors.phone && (
              <p className="mt-1 text-xs text-rose-300">{fieldErrors.phone}</p>
            )}
          </div>
        </div>

        <div>
          <label
            htmlFor="driver-shift-status"
            className="block text-xs font-medium text-slate-300"
          >
            Shift Status
          </label>
          <select
            id="driver-shift-status"
            value={values.shift_status}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, shift_status: e.target.value }))
            }
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
          >
            {SHIFT_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt.replace(/_/g, " ")}
              </option>
            ))}
          </select>
        </div>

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
            {submitting
              ? "Saving..."
              : mode === "create"
                ? "Create Driver"
                : "Save Changes"}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
