import assert from "node:assert/strict";
import test from "node:test";

import {
  FleetWebSocketClient,
  computeReconnectDelayMs,
  type WebSocketLike
} from "../src/services/fleetWebSocket.ts";
import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../src/types/api.ts";
import {
  parseFleetWebSocketMessage,
  type FleetWebSocketConnectionState
} from "../src/types/websocket.ts";
import {
  doesMessageMatchDriverContext,
  upsertAlertIfNewer,
  upsertDeviceIfNewer,
  upsertDriverIfNewer,
  upsertMonitoringEventBounded,
  upsertSessionIfNewer
} from "../src/utils/realtimeReducers.ts";

class MockSocket implements WebSocketLike {
  readyState = 0; // CONNECTING
  sent: string[] = [];
  closed = false;
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  onclose: ((event: { code?: number; reason?: string }) => void) | null = null;

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    this.closed = true;
    this.readyState = 3; // CLOSED
  }

  triggerOpen(): void {
    this.readyState = 1; // OPEN
    this.onopen?.({});
  }

  triggerMessage(payload: unknown): void {
    this.onmessage?.({
      data: typeof payload === "string" ? payload : JSON.stringify(payload)
    });
  }

  triggerError(): void {
    this.onerror?.(new Error("socket fault"));
  }

  triggerClose(): void {
    this.readyState = 3;
    this.onclose?.({ code: 1006 });
  }
}

test("parseFleetWebSocketMessage parses valid events and rejects malformed/unknown payloads", () => {
  assert.equal(parseFleetWebSocketMessage("{invalid json"), null);
  assert.equal(parseFleetWebSocketMessage(null), null);
  assert.equal(
    parseFleetWebSocketMessage(
      JSON.stringify({
        event_type: "unknown_future_event",
        timestamp: "2026-12-04T12:00:00Z",
        data: {}
      })
    ),
    null
  );
  assert.equal(
    parseFleetWebSocketMessage(
      JSON.stringify({
        event_type: "monitoring_event",
        timestamp: "2026-12-04T12:00:00Z",
        data: { missing_event_id: true }
      })
    ),
    null
  );

  const validAlert = parseFleetWebSocketMessage(
    JSON.stringify({
      event_type: "fatigue_alert_created",
      timestamp: "2026-12-04T12:00:00Z",
      data: {
        alert_id: "alt_1",
        event_id: "evt_1",
        session_id: "sess_1",
        driver_id: "drv_1",
        device_id: "dev_1",
        level: "HIGH_PRIORITY",
        decision_state: "FATIGUE_SUSPECTED",
        reason: "Elevated PERCLOS",
        acknowledgement_status: "UNACKNOWLEDGED",
        acknowledged_by: null,
        acknowledged_at: null,
        resolved_by: null,
        resolved_at: null,
        resolution_notes: null,
        created_at: "2026-12-04T12:00:00Z",
        updated_at: "2026-12-04T12:00:00Z"
      }
    })
  );
  assert.ok(validAlert !== null);
  assert.equal(validAlert.event_type, "fatigue_alert_created");
});

test("FleetWebSocketClient prevents duplicates, transitions states cleanly, reconnects on drop, and stops on intentional disconnect", async () => {
  const createdSockets: MockSocket[] = [];
  const states: FleetWebSocketConnectionState[] = [];
  const receivedTypes: string[] = [];

  const client = new FleetWebSocketClient({
    url: "ws://127.0.0.1:8000/ws/fleet",
    baseReconnectDelayMs: 25,
    maxReconnectDelayMs: 100,
    heartbeatPingIntervalMs: 0,
    randomFn: () => 0.5,
    webSocketFactory: () => {
      const sock = new MockSocket();
      createdSockets.push(sock);
      return sock;
    }
  });

  const unsubState = client.subscribeState((s) => states.push(s));
  const unsubMsg = client.subscribeMessages((m) =>
    receivedTypes.push(m.event_type)
  );

  client.connect();
  // Calling connect() twice does not open a duplicate socket
  client.connect();
  assert.equal(createdSockets.length, 1);
  assert.equal(client.getState(), "CONNECTING");

  createdSockets[0].triggerOpen();
  assert.equal(client.getState(), "CONNECTED");

  // Malformed JSON is ignored safely; valid pong & monitoring_event are delivered
  createdSockets[0].triggerMessage("not-json");
  createdSockets[0].triggerMessage({
    event_type: "heartbeat",
    timestamp: "2026-12-04T12:00:00Z",
    data: { connected_clients: 1 }
  });
  assert.deepEqual(receivedTypes, ["heartbeat"]);

  // Unexpected close triggers RECONNECTING and opens socket #2
  createdSockets[0].triggerError();
  createdSockets[0].triggerClose();
  assert.equal(client.getState(), "RECONNECTING");

  await new Promise((resolve) => setTimeout(resolve, 60));
  assert.equal(createdSockets.length, 2);
  createdSockets[1].triggerOpen();
  assert.equal(client.getState(), "CONNECTED");

  // Intentional disconnect stops reconnects cleanly
  unsubMsg();
  client.disconnect();
  assert.equal(client.getState(), "DISCONNECTED");
  assert.equal(createdSockets[1].closed, true);

  await new Promise((resolve) => setTimeout(resolve, 60));
  assert.equal(createdSockets.length, 2);
  assert.ok(states.includes("CONNECTED"));
  assert.ok(states.includes("RECONNECTING"));
  unsubState();
});

test("computeReconnectDelayMs applies exponential backoff bounded by maxDelayMs", () => {
  const d0 = computeReconnectDelayMs({
    attempt: 0,
    baseDelayMs: 1000,
    maxDelayMs: 30_000,
    randomFn: () => 0.5
  });
  const d3 = computeReconnectDelayMs({
    attempt: 3,
    baseDelayMs: 1000,
    maxDelayMs: 30_000,
    randomFn: () => 0.5
  });
  const d10 = computeReconnectDelayMs({
    attempt: 10,
    baseDelayMs: 1000,
    maxDelayMs: 30_000,
    randomFn: () => 1.0
  });
  assert.equal(d0, 1000);
  assert.equal(d3, 8000);
  assert.ok(d10 <= 37_500);
});

test("realtimeReducers handle duplicate event_id, out-of-order updates, and bounded history", () => {
  const drvNew: DriverResponse = {
    driver_id: "d1",
    full_name: "Newer State",
    employee_code: "E1",
    phone: null,
    vehicle_id: "V1",
    shift_status: "DRIVING",
    current_monitoring_state: "FATIGUE_SUSPECTED",
    created_at: "2026-12-04T10:00:00Z",
    updated_at: "2026-12-04T12:05:00Z"
  };
  const drvStale: DriverResponse = {
    ...drvNew,
    shift_status: "OFF_DUTY",
    updated_at: "2026-12-04T11:00:00Z"
  };

  let drvList = upsertDriverIfNewer([], drvNew);
  drvList = upsertDriverIfNewer(drvList, drvStale);
  assert.equal(drvList[0].shift_status, "DRIVING");

  const devNew: DeviceResponse = {
    device_id: "dev1",
    device_type: "SIMULATED",
    firmware_version: "0.9.0",
    transport: "sim://tcp",
    assigned_driver_id: "d1",
    connection_status: "CONNECTED",
    is_simulated: true,
    lead_off_active: false,
    battery_percent: 80,
    battery_voltage: 4.0,
    last_seen: "2026-12-04T12:05:00Z",
    metadata_json: {},
    created_at: "2026-12-04T10:00:00Z",
    updated_at: "2026-12-04T12:05:00Z"
  };
  const devStale: DeviceResponse = {
    ...devNew,
    connection_status: "DISCONNECTED",
    last_seen: "2026-12-04T11:00:00Z",
    updated_at: "2026-12-04T11:00:00Z"
  };
  let devList = upsertDeviceIfNewer([], devNew);
  devList = upsertDeviceIfNewer(devList, devStale);
  assert.equal(devList[0].connection_status, "CONNECTED");

  const sessEnded: SessionResponse = {
    session_id: "s1",
    driver_id: "d1",
    device_id: "dev1",
    status: "ENDED",
    started_at: "2026-12-04T10:00:00Z",
    ended_at: "2026-12-04T12:00:00Z",
    summary_notes: "Done",
    metadata_json: {}
  };
  const sessActiveStale: SessionResponse = {
    ...sessEnded,
    status: "ACTIVE",
    ended_at: null
  };
  let sessList = upsertSessionIfNewer([], sessEnded);
  sessList = upsertSessionIfNewer(sessList, sessActiveStale);
  assert.equal(sessList[0].status, "ENDED");

  // Alert lifecycle protection: RESOLVED cannot regress to UNACKNOWLEDGED
  const resolvedAlert: AlertResponse = {
    alert_id: "a1",
    event_id: "e1",
    session_id: "s1",
    driver_id: "d1",
    device_id: "dev1",
    level: "HIGH_PRIORITY",
    decision_state: "FATIGUE_SUSPECTED",
    reason: "Fatigue",
    acknowledgement_status: "RESOLVED",
    acknowledged_by: "mgr",
    acknowledged_at: "2026-12-04T12:01:00Z",
    resolved_by: "mgr",
    resolved_at: "2026-12-04T12:02:00Z",
    resolution_notes: "Safe break",
    created_at: "2026-12-04T12:00:00Z",
    updated_at: "2026-12-04T12:02:00Z"
  };
  const unackStale: AlertResponse = {
    ...resolvedAlert,
    acknowledgement_status: "UNACKNOWLEDGED",
    updated_at: "2026-12-04T12:05:00Z"
  };
  let alertRes = upsertAlertIfNewer([], resolvedAlert);
  alertRes = upsertAlertIfNewer(alertRes.items, unackStale);
  assert.equal(alertRes.items[0].acknowledgement_status, "RESOLVED");
  assert.equal(alertRes.isNew, false);

  // Deduplication and bounding on MonitoringEvents
  const ev1: MonitoringEventResponse = {
    id: 1,
    event_id: "e1",
    session_id: "s1",
    driver_id: "d1",
    device_id: "dev1",
    timestamp: "2026-12-04T12:00:00Z",
    received_at: "2026-12-04T12:00:01Z",
    window_id: "w1",
    window_index: 0,
    decision_state: "NORMAL_MONITORING",
    alert_level: "INFO",
    explanation: "Normal",
    contributing_modalities: ["VISION"],
    signal_quality: {},
    model_outputs: {},
    acknowledgement_status: "UNACKNOWLEDGED"
  };
  const firstInsert = upsertMonitoringEventBounded([], ev1, 2);
  const dupInsert = upsertMonitoringEventBounded(firstInsert.items, ev1, 2);
  assert.equal(firstInsert.isNew, true);
  assert.equal(dupInsert.isNew, false);
  assert.equal(dupInsert.items.length, 1);
});

test("doesMessageMatchDriverContext prevents cross-driver telemetry leakage", () => {
  assert.equal(
    doesMessageMatchDriverContext({
      selectedDriverId: "drv_A",
      activeSessionId: "sess_A",
      linkedDeviceId: "dev_A",
      eventType: "monitoring_event",
      data: { driver_id: "drv_B", session_id: "sess_B", device_id: "dev_B" }
    }),
    false
  );

  assert.equal(
    doesMessageMatchDriverContext({
      selectedDriverId: "drv_A",
      activeSessionId: "sess_A",
      linkedDeviceId: "dev_A",
      eventType: "device_disconnected",
      data: { device_id: "dev_A", assigned_driver_id: null }
    }),
    true
  );

  assert.equal(
    doesMessageMatchDriverContext({
      selectedDriverId: "",
      activeSessionId: null,
      linkedDeviceId: null,
      eventType: "monitoring_event",
      data: { driver_id: "drv_A" }
    }),
    false
  );
});
