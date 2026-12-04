import assert from "node:assert/strict";
import test from "node:test";

import type {
  DispatchAssignmentResponse,
  DispatchRequestResponse,
  ShiftResponse
} from "../src/types/api.ts";
import { parseFleetWebSocketMessage } from "../src/types/websocket.ts";
import {
  upsertDispatchAssignmentBounded,
  upsertDispatchRequestIfNewer,
  upsertShiftIfNewer
} from "../src/utils/realtimeReducers.ts";

function makeShift(overrides: Partial<ShiftResponse> = {}): ShiftResponse {
  return {
    shift_id: "shf_1",
    shift_name: "Morning Express",
    start_time: "2026-12-05T08:00:00Z",
    end_time: "2026-12-05T16:00:00Z",
    status: "SCHEDULED",
    required_drivers: 1,
    assigned_count: 0,
    checked_in_count: 0,
    missed_check_in_count: 0,
    coverage_pct: 0,
    vehicle_id: "TRK-1",
    required_qualification: null,
    break_schedule: [],
    notes: null,
    assignments: [],
    created_at: "2026-12-05T00:00:00Z",
    updated_at: "2026-12-05T00:00:00Z",
    ...overrides
  };
}

function makeRequest(
  overrides: Partial<DispatchRequestResponse> = {}
): DispatchRequestResponse {
  return {
    request_id: "dsp_1",
    title: "North Route",
    route_description: "A -> B",
    vehicle_id: "TRK-1",
    required_qualification: null,
    scheduled_start: "2026-12-05T10:00:00Z",
    scheduled_end: "2026-12-05T14:00:00Z",
    priority: "NORMAL",
    status: "OPEN",
    assigned_driver_id: null,
    assigned_at: null,
    created_by: "mgr_1",
    notes: null,
    created_at: "2026-12-05T08:00:00Z",
    updated_at: "2026-12-05T08:00:00Z",
    ...overrides
  };
}

function makeAssignment(
  overrides: Partial<DispatchAssignmentResponse> = {}
): DispatchAssignmentResponse {
  return {
    dispatch_assignment_id: "das_1",
    request_id: "dsp_1",
    driver_id: "drv_1",
    driver_name: "Driver One",
    request_title: "North Route",
    decision_type: "CONFIRMED",
    status: "ACTIVE",
    recommended_rank: 1,
    recommendation_score: 92.5,
    was_top_recommendation: true,
    override_reason: null,
    safety_review_acknowledged: false,
    explanation_summary: "Top ranked driver",
    factor_breakdown: {},
    decided_by: "mgr_1",
    decided_at: "2026-12-05T08:30:00Z",
    created_at: "2026-12-05T08:30:00Z",
    ...overrides
  };
}

test("parseFleetWebSocketMessage parses all 11 Module 11 event types cleanly", () => {
  const shift = makeShift();
  const req = makeRequest();
  const asgn = makeAssignment();

  const payloads: Array<{ event_type: string; timestamp: string; data: unknown }> =
    [
      { event_type: "shift_created", timestamp: "2026-12-05T08:00:00Z", data: shift },
      { event_type: "shift_updated", timestamp: "2026-12-05T08:01:00Z", data: shift },
      { event_type: "shift_started", timestamp: "2026-12-05T08:02:00Z", data: shift },
      { event_type: "shift_completed", timestamp: "2026-12-05T16:00:00Z", data: shift },
      {
        event_type: "driver_checked_in",
        timestamp: "2026-12-05T08:02:00Z",
        data: { shift_id: "shf_1", driver_id: "drv_1", shift }
      },
      {
        event_type: "driver_checked_out",
        timestamp: "2026-12-05T16:00:00Z",
        data: { shift_id: "shf_1", driver_id: "drv_1", shift }
      },
      {
        event_type: "driver_assignment_changed",
        timestamp: "2026-12-05T07:50:00Z",
        data: {
          action: "assigned",
          shift_id: "shf_1",
          driver_id: "drv_1",
          assignment_id: "asg_1",
          shift
        }
      },
      {
        event_type: "dispatch_request_created",
        timestamp: "2026-12-05T08:00:00Z",
        data: req
      },
      {
        event_type: "dispatch_recommendation_generated",
        timestamp: "2026-12-05T08:05:00Z",
        data: {
          request_id: "dsp_1",
          eligible_count: 2,
          excluded_count: 1,
          top_driver_id: "drv_1",
          generated_at: "2026-12-05T08:05:00Z"
        }
      },
      {
        event_type: "dispatch_assignment_confirmed",
        timestamp: "2026-12-05T08:30:00Z",
        data: asgn
      },
      {
        event_type: "dispatch_assignment_overridden",
        timestamp: "2026-12-05T08:35:00Z",
        data: { ...asgn, decision_type: "OVERRIDDEN", override_reason: "Manager override" }
      }
    ];

  for (const p of payloads) {
    const parsed = parseFleetWebSocketMessage(JSON.stringify(p));
    assert.ok(parsed, `Expected ${p.event_type} to parse cleanly`);
    assert.equal(parsed.event_type, p.event_type);
  }

  // Missing required identifier fails validation cleanly
  assert.equal(
    parseFleetWebSocketMessage(
      JSON.stringify({
        event_type: "dispatch_assignment_overridden",
        timestamp: "2026-12-05T08:35:00Z",
        data: { request_id: "dsp_1" }
      })
    ),
    null
  );
});

test("Module 11 realtime reducers deduplicate duplicate events and reject stale updates", () => {
  const s1 = makeShift({ updated_at: "2026-12-05T08:05:00Z", status: "ACTIVE" });
  const s1Stale = makeShift({
    updated_at: "2026-12-05T08:01:00Z",
    status: "SCHEDULED"
  });
  const s1Newer = makeShift({
    updated_at: "2026-12-05T16:00:00Z",
    status: "COMPLETED"
  });

  const r1 = upsertShiftIfNewer([], s1);
  assert.equal(r1.isNew, true);
  assert.equal(r1.items.length, 1);

  const rDup = upsertShiftIfNewer(r1.items, s1Stale);
  assert.equal(rDup.isNew, false);
  assert.equal(rDup.items[0].status, "ACTIVE");

  const rUpd = upsertShiftIfNewer(rDup.items, s1Newer);
  assert.equal(rUpd.isNew, false);
  assert.equal(rUpd.items[0].status, "COMPLETED");

  const req1 = makeRequest();
  const reqRes = upsertDispatchRequestIfNewer([req1], req1);
  assert.equal(reqRes.isNew, false);
  assert.equal(reqRes.items.length, 1);

  const asgn1 = makeAssignment();
  const asgnRes1 = upsertDispatchAssignmentBounded([], asgn1);
  const asgnResDup = upsertDispatchAssignmentBounded(asgnRes1.items, asgn1);
  assert.equal(asgnRes1.isNew, true);
  assert.equal(asgnResDup.isNew, false);
  assert.equal(asgnResDup.items.length, 1);
});
