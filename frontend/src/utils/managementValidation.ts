import type { DeviceResponse, SessionResponse } from "../types/api.ts";

export interface DriverFormValues {
  driver_id: string;
  full_name: string;
  employee_code: string;
  phone: string;
  vehicle_id: string;
  shift_status: string;
}

export interface DeviceRegisterFormValues {
  device_id: string;
  device_type: string;
  firmware_version: string;
  transport: string;
  assigned_driver_id: string;
  connection_status: string;
  is_simulated: boolean;
  battery_percent: string;
  battery_voltage: string;
}

export interface AssignmentConflictCheck {
  requiresConfirmation: boolean;
  reason: string | null;
}

export function validateDriverForm(
  values: DriverFormValues,
  mode: "create" | "edit"
): Record<string, string> {
  const errors: Record<string, string> = {};

  const fullName = values.full_name.trim();
  if (!fullName) {
    errors.full_name = "Full name is required.";
  } else if (fullName.length > 120) {
    errors.full_name = "Full name must be 120 characters or fewer.";
  }

  if (mode === "create") {
    const empCode = values.employee_code.trim();
    if (!empCode) {
      errors.employee_code = "Employee code is required.";
    } else if (empCode.length > 64) {
      errors.employee_code = "Employee code must be 64 characters or fewer.";
    }

    const customId = values.driver_id.trim();
    if (customId.length > 64) {
      errors.driver_id = "Driver ID must be 64 characters or fewer.";
    } else if (customId && /\s/.test(customId)) {
      errors.driver_id = "Driver ID cannot contain whitespace.";
    }
  }

  if (values.phone.trim().length > 32) {
    errors.phone = "Phone number must be 32 characters or fewer.";
  }

  if (values.vehicle_id.trim().length > 64) {
    errors.vehicle_id = "Vehicle ID must be 64 characters or fewer.";
  }

  return errors;
}

export function validateDeviceRegisterForm(
  values: DeviceRegisterFormValues
): Record<string, string> {
  const errors: Record<string, string> = {};

  const devId = values.device_id.trim();
  if (!devId) {
    errors.device_id =
      "Device ID is required (enter an explicit physical or simulated hardware ID).";
  } else if (devId.length > 64) {
    errors.device_id = "Device ID must be 64 characters or fewer.";
  } else if (/\s/.test(devId)) {
    errors.device_id = "Device ID cannot contain spaces.";
  }

  if (values.firmware_version.trim().length > 32) {
    errors.firmware_version =
      "Firmware version must be 32 characters or fewer.";
  }

  if (values.transport.trim().length > 64) {
    errors.transport = "Transport must be 64 characters or fewer.";
  }

  if (values.battery_percent.trim() !== "") {
    const pct = Number(values.battery_percent);
    if (!Number.isFinite(pct) || pct < 0 || pct > 100) {
      errors.battery_percent = "Battery percentage must be between 0 and 100.";
    }
  }

  if (values.battery_voltage.trim() !== "") {
    const volts = Number(values.battery_voltage);
    if (!Number.isFinite(volts) || volts < 0 || volts > 20) {
      errors.battery_voltage = "Battery voltage must be between 0 and 20 V.";
    }
  }

  return errors;
}

/**
 * Evaluate whether assigning/unassigning a device conflicts with an existing
 * assignment or active monitoring session and therefore requires confirmation.
 */
export function evaluateAssignmentChange(params: {
  device: DeviceResponse;
  targetDriverId: string | null;
  allDevices: DeviceResponse[];
  activeSessions: SessionResponse[];
}): AssignmentConflictCheck {
  const { device, targetDriverId, allDevices, activeSessions } = params;

  const hasActiveDeviceSession = activeSessions.some(
    (s) => s.status === "ACTIVE" && s.device_id === device.device_id
  );

  if (targetDriverId === null) {
    if (!device.assigned_driver_id) {
      return { requiresConfirmation: false, reason: null };
    }
    return {
      requiresConfirmation: true,
      reason: hasActiveDeviceSession
        ? `Device ${device.device_id} currently has an ACTIVE session and is assigned to ${device.assigned_driver_id}. Removing this assignment will unbind the device from future telemetry context.`
        : `Remove driver assignment (${device.assigned_driver_id}) from device ${device.device_id}?`
    };
  }

  const reasons: string[] = [];

  if (
    device.assigned_driver_id &&
    device.assigned_driver_id !== targetDriverId
  ) {
    reasons.push(
      `Device ${device.device_id} is currently assigned to driver ${device.assigned_driver_id}`
    );
  }

  const otherAssignedDevice = allDevices.find(
    (other) =>
      other.device_id !== device.device_id &&
      other.assigned_driver_id === targetDriverId
  );
  if (otherAssignedDevice) {
    reasons.push(
      `Driver ${targetDriverId} already has device ${otherAssignedDevice.device_id} assigned (Module 9 allows multiple devices per driver unless you unassign the old unit)`
    );
  }

  if (hasActiveDeviceSession) {
    reasons.push(
      `Device ${device.device_id} currently has an ACTIVE monitoring session`
    );
  }

  if (reasons.length === 0) {
    return { requiresConfirmation: false, reason: null };
  }

  return {
    requiresConfirmation: true,
    reason: `${reasons.join(". ")}. Proceed with assigning ${device.device_id} to ${targetDriverId}?`
  };
}

export function formatBackendWriteError(
  statusCode: number | null,
  message: string
): string {
  switch (statusCode) {
    case 401:
      return `Authentication required (HTTP 401): ${message}`;
    case 403:
      return `Permission denied (HTTP 403): ${message}`;
    case 404:
      return `Referenced record not found (HTTP 404): ${message}`;
    case 409:
      return `Conflict with existing record (HTTP 409): ${message}`;
    case 422:
      return `Validation rejected by backend schema (HTTP 422): ${message}`;
    default:
      return message;
  }
}

export function computePaginationRange(params: {
  total: number;
  limit: number;
  offset: number;
}): {
  currentPage: number;
  totalPages: number;
  fromItem: number;
  toItem: number;
} {
  const safeLimit = Math.max(1, params.limit);
  const totalPages = Math.max(1, Math.ceil(params.total / safeLimit));
  const currentPage = Math.min(
    totalPages,
    Math.floor(params.offset / safeLimit) + 1
  );
  const fromItem = params.total === 0 ? 0 : params.offset + 1;
  const toItem = Math.min(params.total, params.offset + safeLimit);
  return { currentPage, totalPages, fromItem, toItem };
}
