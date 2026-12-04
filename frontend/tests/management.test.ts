import assert from "node:assert/strict";
import test from "node:test";

import type { DeviceResponse, SessionResponse } from "../src/types/api.ts";
import {
  computePaginationRange,
  evaluateAssignmentChange,
  formatBackendWriteError,
  validateDeviceRegisterForm,
  validateDriverForm
} from "../src/utils/managementValidation.ts";

test("validateDriverForm enforces required fields and create/edit schema boundaries", () => {
  const emptyCreate = validateDriverForm(
    {
      driver_id: "drv bad",
      full_name: " ",
      employee_code: "",
      phone: "",
      vehicle_id: "",
      shift_status: "OFF_DUTY"
    },
    "create"
  );
  assert.ok(emptyCreate.full_name);
  assert.ok(emptyCreate.employee_code);
  assert.ok(emptyCreate.driver_id);

  const validEdit = validateDriverForm(
    {
      driver_id: "drv_1",
      full_name: "Aarav Mehta",
      employee_code: "",
      phone: "+91-90000-00001",
      vehicle_id: "TRK-101",
      shift_status: "DRIVING"
    },
    "edit"
  );
  assert.deepEqual(validEdit, {});
});

test("validateDeviceRegisterForm validates explicit device_id and numeric battery ranges", () => {
  const invalid = validateDeviceRegisterForm({
    device_id: "bad id",
    device_type: "ESP32",
    firmware_version: "0.9.0",
    transport: "serial",
    assigned_driver_id: "",
    connection_status: "DISCONNECTED",
    is_simulated: false,
    battery_percent: "150",
    battery_voltage: "-1"
  });
  assert.ok(invalid.device_id);
  assert.ok(invalid.battery_percent);
  assert.ok(invalid.battery_voltage);

  const valid = validateDeviceRegisterForm({
    device_id: "esp32_01",
    device_type: "ESP32",
    firmware_version: "0.9.0",
    transport: "serial:///dev/cu.usbserial-0001",
    assigned_driver_id: "drv_1",
    connection_status: "DISCONNECTED",
    is_simulated: false,
    battery_percent: "88",
    battery_voltage: "4.05"
  });
  assert.deepEqual(valid, {});
});

test("evaluateAssignmentChange flags reassignments, multi-device drivers, active sessions, and unassigns", () => {
  const dev1: DeviceResponse = {
    device_id: "dev_1",
    device_type: "SIMULATED",
    firmware_version: "0.9.0",
    transport: "sim://tcp",
    assigned_driver_id: "drv_1",
    connection_status: "CONNECTED",
    is_simulated: true,
    lead_off_active: false,
    battery_percent: 90,
    battery_voltage: 4.1,
    last_seen: "2026-12-04T12:00:00Z",
    metadata_json: {},
    created_at: "2026-12-04T11:00:00Z",
    updated_at: "2026-12-04T12:00:00Z"
  };
  const dev2: DeviceResponse = {
    ...dev1,
    device_id: "dev_2",
    assigned_driver_id: null
  };
  const activeSession: SessionResponse = {
    session_id: "sess_1",
    driver_id: "drv_1",
    device_id: "dev_1",
    status: "ACTIVE",
    started_at: "2026-12-04T11:30:00Z",
    ended_at: null,
    summary_notes: null,
    metadata_json: {}
  };

  // Unassigning an active device requires confirmation
  const unassignCheck = evaluateAssignmentChange({
    device: dev1,
    targetDriverId: null,
    allDevices: [dev1, dev2],
    activeSessions: [activeSession]
  });
  assert.equal(unassignCheck.requiresConfirmation, true);
  assert.ok(unassignCheck.reason?.includes("ACTIVE session"));

  // Assigning dev2 to drv_1 (who already has dev_1) requires confirmation
  const multiDevCheck = evaluateAssignmentChange({
    device: dev2,
    targetDriverId: "drv_1",
    allDevices: [dev1, dev2],
    activeSessions: [activeSession]
  });
  assert.equal(multiDevCheck.requiresConfirmation, true);
  assert.ok(multiDevCheck.reason?.includes("dev_1"));

  // Clean assignment to unassigned device & unassigned driver requires no extra warning
  const cleanCheck = evaluateAssignmentChange({
    device: dev2,
    targetDriverId: "drv_unassigned",
    allDevices: [dev1, dev2],
    activeSessions: [activeSession]
  });
  assert.equal(cleanCheck.requiresConfirmation, false);
});

test("formatBackendWriteError and computePaginationRange handle HTTP status codes and empty totals cleanly", () => {
  assert.ok(formatBackendWriteError(409, "Duplicate employee_code").includes("HTTP 409"));
  assert.ok(formatBackendWriteError(422, "Validation error").includes("HTTP 422"));
  assert.ok(formatBackendWriteError(403, "Forbidden").includes("HTTP 403"));
  assert.ok(formatBackendWriteError(401, "Unauthorized").includes("HTTP 401"));
  assert.ok(formatBackendWriteError(404, "Not found").includes("HTTP 404"));

  assert.deepEqual(
    computePaginationRange({ total: 0, limit: 10, offset: 0 }),
    { currentPage: 1, totalPages: 1, fromItem: 0, toItem: 0 }
  );
  assert.deepEqual(
    computePaginationRange({ total: 25, limit: 10, offset: 10 }),
    { currentPage: 2, totalPages: 3, fromItem: 11, toItem: 20 }
  );
});
