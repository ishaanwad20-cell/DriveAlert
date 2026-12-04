import assert from "node:assert/strict";
import test from "node:test";

import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../src/types/api.ts";
import {
  aggregateMonitoringEventsChart,
  buildRecentActivityFeed,
  computeOverviewKpis
} from "../src/utils/overviewAggregation.ts";

test("computeOverviewKpis counts drivers, devices, sessions, and open alerts accurately", () => {
  const drivers: DriverResponse[] = [
    {
      driver_id: "d1",
      full_name: "Driver One",
      employee_code: "E1",
      phone: null,
      vehicle_id: "V1",
      shift_status: "DRIVING",
      current_monitoring_state: "NORMAL_MONITORING",
      created_at: "2026-12-04T10:00:00Z",
      updated_at: "2026-12-04T10:00:00Z"
    },
    {
      driver_id: "d2",
      full_name: "Driver Two",
      employee_code: "E2",
      phone: null,
      vehicle_id: null,
      shift_status: "ON_DUTY",
      current_monitoring_state: "IDLE",
      created_at: "2026-12-04T10:00:00Z",
      updated_at: "2026-12-04T10:00:00Z"
    }
  ];

  const devices: DeviceResponse[] = [
    {
      device_id: "dev1",
      device_type: "SIMULATED",
      firmware_version: "0.9.0",
      transport: "sim://tcp",
      assigned_driver_id: "d1",
      connection_status: "CONNECTED",
      is_simulated: true,
      lead_off_active: false,
      battery_percent: 88,
      battery_voltage: 4.1,
      last_seen: "2026-12-04T10:05:00Z",
      metadata_json: {},
      created_at: "2026-12-04T10:00:00Z",
      updated_at: "2026-12-04T10:05:00Z"
    },
    {
      device_id: "dev2",
      device_type: "ESP32",
      firmware_version: "0.8.0",
      transport: "/dev/ttyUSB0",
      assigned_driver_id: "d2",
      connection_status: "ERROR",
      is_simulated: false,
      lead_off_active: true,
      battery_percent: null,
      battery_voltage: null,
      last_seen: null,
      metadata_json: {},
      created_at: "2026-12-04T10:00:00Z",
      updated_at: "2026-12-04T10:04:00Z"
    }
  ];

  const alerts: AlertResponse[] = [
    {
      alert_id: "a1",
      event_id: "e1",
      session_id: "s1",
      driver_id: "d1",
      device_id: "dev1",
      level: "HIGH_PRIORITY",
      decision_state: "FATIGUE_SUSPECTED",
      reason: "Test alert",
      acknowledgement_status: "UNACKNOWLEDGED",
      acknowledged_by: null,
      acknowledged_at: null,
      resolved_by: null,
      resolved_at: null,
      resolution_notes: null,
      created_at: "2026-12-04T10:05:00Z",
      updated_at: "2026-12-04T10:05:00Z"
    },
    {
      alert_id: "a2",
      event_id: "e2",
      session_id: "s1",
      driver_id: "d1",
      device_id: "dev1",
      level: "WARNING",
      decision_state: "LIMITED_MONITORING",
      reason: "Resolved test alert",
      acknowledgement_status: "RESOLVED",
      acknowledged_by: "mgr",
      acknowledged_at: "2026-12-04T10:02:00Z",
      resolved_by: "mgr",
      resolved_at: "2026-12-04T10:03:00Z",
      resolution_notes: "Cleared",
      created_at: "2026-12-04T10:01:00Z",
      updated_at: "2026-12-04T10:03:00Z"
    }
  ];

  const kpis = computeOverviewKpis({
    drivers,
    driversTotal: 2,
    devices,
    devicesTotal: 2,
    activeSessionsTotal: 1,
    alerts,
    alertsTotal: 2
  });

  assert.equal(kpis.registeredDriversTotal, 2);
  assert.equal(kpis.driversDriving, 1);
  assert.equal(kpis.driversOnDutyOrDriving, 2);
  assert.equal(kpis.connectedDevices, 1);
  assert.equal(kpis.errorDevices, 1);
  assert.equal(kpis.leadOffDevices, 1);
  assert.equal(kpis.simulatedDevices, 1);
  assert.equal(kpis.physicalDevices, 1);
  assert.equal(kpis.activeSessionsTotal, 1);
  assert.equal(kpis.openAlertsCount, 1);
  assert.equal(kpis.unacknowledgedAlertsCount, 1);
});

test("aggregateMonitoringEventsChart sorts chronologically and marks partial samples", () => {
  const events: MonitoringEventResponse[] = [
    {
      id: 2,
      event_id: "ev2",
      session_id: "s1",
      driver_id: "d1",
      device_id: "dev1",
      timestamp: "2026-12-04T10:05:30Z",
      received_at: "2026-12-04T10:05:31Z",
      window_id: "w2",
      window_index: 1,
      decision_state: "FATIGUE_SUSPECTED",
      alert_level: "HIGH_PRIORITY",
      explanation: "Later high priority",
      contributing_modalities: ["VISION"],
      signal_quality: {},
      model_outputs: {},
      acknowledgement_status: "UNACKNOWLEDGED"
    },
    {
      id: 1,
      event_id: "ev1",
      session_id: "s1",
      driver_id: "d1",
      device_id: "dev1",
      timestamp: "2026-12-04T10:01:10Z",
      received_at: "2026-12-04T10:01:11Z",
      window_id: "w1",
      window_index: 0,
      decision_state: "NORMAL_MONITORING",
      alert_level: "INFO",
      explanation: "Earlier normal",
      contributing_modalities: ["VISION", "ECG_HRV"],
      signal_quality: {},
      model_outputs: {},
      acknowledgement_status: "UNACKNOWLEDGED"
    },
    {
      id: 3,
      event_id: "ev_bad_ts",
      session_id: "s1",
      driver_id: null,
      device_id: null,
      timestamp: "not-a-timestamp",
      received_at: "2026-12-04T10:01:11Z",
      window_id: null,
      window_index: null,
      decision_state: "NORMAL_MONITORING",
      alert_level: "INFO",
      explanation: "",
      contributing_modalities: [],
      signal_quality: {},
      model_outputs: {},
      acknowledgement_status: "UNACKNOWLEDGED"
    }
  ];

  const series = aggregateMonitoringEventsChart(events, 500);
  assert.equal(series.buckets.length, 2);
  assert.ok(series.buckets[0].bucketIso < series.buckets[1].bucketIso);
  assert.equal(series.buckets[0].normalEvents, 1);
  assert.equal(series.buckets[1].highPriorityOrSystemEvents, 1);
  assert.equal(series.isPartialSample, true);
  assert.equal(series.sampledCount, 2);
});

test("buildRecentActivityFeed combines sessions, alerts, events, and disconnects newest-first", () => {
  const sessions: SessionResponse[] = [
    {
      session_id: "s1",
      driver_id: "d1",
      device_id: "dev1",
      status: "ACTIVE",
      started_at: "2026-12-04T10:00:00Z",
      ended_at: null,
      summary_notes: null,
      metadata_json: {}
    }
  ];
  const feed = buildRecentActivityFeed({
    events: [],
    alerts: [],
    sessions,
    devices: [
      {
        device_id: "dev2",
        device_type: "SIMULATED",
        firmware_version: "0.9.0",
        transport: "sim://tcp",
        assigned_driver_id: null,
        connection_status: "DISCONNECTED",
        is_simulated: true,
        lead_off_active: false,
        battery_percent: null,
        battery_voltage: null,
        last_seen: "2026-12-04T10:06:00Z",
        metadata_json: {},
        created_at: "2026-12-04T10:00:00Z",
        updated_at: "2026-12-04T10:06:00Z"
      }
    ],
    driverLookup: {}
  });

  assert.equal(feed.length, 2);
  assert.equal(feed[0].category, "DEVICE_DISCONNECTED");
  assert.equal(feed[1].category, "SESSION_STARTED");
});
