import type {
  AlertResponse,
  DeviceResponse,
  DispatchAssignmentResponse,
  DispatchRequestResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse,
  ShiftResponse
} from "../types/api.ts";

export const MAX_REALTIME_EVENTS = 200;
export const MAX_REALTIME_ALERTS = 100;

export function parseTimestampMs(iso: string | null | undefined): number {
  if (!iso) return 0;
  const ms = new Date(iso).getTime();
  return Number.isNaN(ms) ? 0 : ms;
}

/**
 * Merge a DriverResponse only if the incoming record is newer or equal,
 * protecting against out-of-order stale WebSocket packets.
 */
export function upsertDriverIfNewer(
  existingList: DriverResponse[],
  incoming: DriverResponse
): DriverResponse[] {
  const idx = existingList.findIndex((d) => d.driver_id === incoming.driver_id);
  if (idx === -1) {
    return [incoming, ...existingList];
  }
  const current = existingList[idx];
  if (
    parseTimestampMs(incoming.updated_at) <
    parseTimestampMs(current.updated_at)
  ) {
    return existingList;
  }
  const next = [...existingList];
  next[idx] = incoming;
  return next;
}

/**
 * Merge a DeviceResponse protecting against out-of-order stale status updates.
 */
export function upsertDeviceIfNewer(
  existingList: DeviceResponse[],
  incoming: DeviceResponse
): DeviceResponse[] {
  const idx = existingList.findIndex((d) => d.device_id === incoming.device_id);
  if (idx === -1) {
    return [incoming, ...existingList];
  }
  const current = existingList[idx];
  const incomingMs = Math.max(
    parseTimestampMs(incoming.updated_at),
    parseTimestampMs(incoming.last_seen)
  );
  const currentMs = Math.max(
    parseTimestampMs(current.updated_at),
    parseTimestampMs(current.last_seen)
  );
  if (incomingMs < currentMs) {
    return existingList;
  }
  const next = [...existingList];
  next[idx] = incoming;
  return next;
}

/**
 * Merge a SessionResponse without regressing an ENDED/INTERRUPTED session back to ACTIVE.
 */
export function upsertSessionIfNewer(
  existingList: SessionResponse[],
  incoming: SessionResponse
): SessionResponse[] {
  const idx = existingList.findIndex(
    (s) => s.session_id === incoming.session_id
  );
  if (idx === -1) {
    return [incoming, ...existingList];
  }
  const current = existingList[idx];
  if (current.ended_at && !incoming.ended_at) {
    return existingList;
  }
  const next = [...existingList];
  next[idx] = incoming;
  return next;
}

/**
 * Insert or update a MonitoringEventResponse idempotently by `event_id`,
 * sorted newest-first and capped at `maxItems`.
 */
export function upsertMonitoringEventBounded(
  existingList: MonitoringEventResponse[],
  incoming: MonitoringEventResponse,
  maxItems = MAX_REALTIME_EVENTS
): { items: MonitoringEventResponse[]; isNew: boolean } {
  const idx = existingList.findIndex((e) => e.event_id === incoming.event_id);
  if (idx !== -1) {
    const current = existingList[idx];
    // Preserve newer acknowledgement status updates if received
    if (
      current.acknowledgement_status === incoming.acknowledgement_status &&
      parseTimestampMs(incoming.received_at) <=
        parseTimestampMs(current.received_at)
    ) {
      return { items: existingList, isNew: false };
    }
    const updated = [...existingList];
    updated[idx] = incoming;
    return { items: updated, isNew: false };
  }

  const merged = [incoming, ...existingList]
    .sort((a, b) => parseTimestampMs(b.timestamp) - parseTimestampMs(a.timestamp))
    .slice(0, maxItems);
  return { items: merged, isNew: true };
}

const ALERT_LIFECYCLE_RANK: Record<string, number> = {
  UNACKNOWLEDGED: 0,
  ACKNOWLEDGED: 1,
  RESOLVED: 2
};

/**
 * Insert or update an AlertResponse idempotently by `alert_id`, preventing
 * lifecycle regression (e.g. RESOLVED -> UNACKNOWLEDGED) or stale overwrites.
 */
export function upsertAlertIfNewer(
  existingList: AlertResponse[],
  incoming: AlertResponse,
  maxItems = MAX_REALTIME_ALERTS
): { items: AlertResponse[]; isNew: boolean } {
  const idx = existingList.findIndex((a) => a.alert_id === incoming.alert_id);
  if (idx === -1) {
    const merged = [incoming, ...existingList]
      .sort(
        (a, b) =>
          parseTimestampMs(b.created_at) - parseTimestampMs(a.created_at)
      )
      .slice(0, maxItems);
    return { items: merged, isNew: true };
  }

  const current = existingList[idx];
  const curRank = ALERT_LIFECYCLE_RANK[current.acknowledgement_status] ?? 0;
  const incRank = ALERT_LIFECYCLE_RANK[incoming.acknowledgement_status] ?? 0;

  if (incRank < curRank) {
    return { items: existingList, isNew: false };
  }
  if (
    incRank === curRank &&
    parseTimestampMs(incoming.updated_at) <
      parseTimestampMs(current.updated_at)
  ) {
    return { items: existingList, isNew: false };
  }

  const updated = [...existingList];
  updated[idx] = incoming;
  return { items: updated, isNew: false };
}

export function doesMessageMatchDriverContext(params: {
  selectedDriverId: string;
  activeSessionId: string | null;
  linkedDeviceId: string | null;
  eventType: string;
  data: Record<string, unknown>;
}): boolean {
  const {
    selectedDriverId,
    activeSessionId,
    linkedDeviceId,
    eventType,
    data
  } = params;

  if (!selectedDriverId) {
    return false;
  }

  const msgDriverId =
    typeof data.driver_id === "string" ? data.driver_id : null;
  const msgAssignedDriverId =
    typeof data.assigned_driver_id === "string"
      ? data.assigned_driver_id
      : null;
  const msgDeviceId =
    typeof data.device_id === "string" ? data.device_id : null;
  const msgSessionId =
    typeof data.session_id === "string" ? data.session_id : null;

  if (eventType === "driver_status_updated") {
    return msgDriverId === selectedDriverId;
  }

  if (eventType === "device_connected" || eventType === "device_disconnected") {
    return (
      msgAssignedDriverId === selectedDriverId ||
      (linkedDeviceId !== null && msgDeviceId === linkedDeviceId)
    );
  }

  if (msgDriverId !== null) {
    return msgDriverId === selectedDriverId;
  }
  if (activeSessionId !== null && msgSessionId === activeSessionId) {
    return true;
  }
  if (linkedDeviceId !== null && msgDeviceId === linkedDeviceId) {
    return true;
  }
  return false;
}

/**
 * Insert or update a ShiftResponse idempotently by `shift_id`,
 * ignoring stale `updated_at` packets cleanly.
 */
export function upsertShiftIfNewer(
  existingList: ShiftResponse[],
  incoming: ShiftResponse
): { items: ShiftResponse[]; isNew: boolean } {
  const idx = existingList.findIndex((s) => s.shift_id === incoming.shift_id);
  if (idx === -1) {
    const merged = [incoming, ...existingList].sort(
      (a, b) => parseTimestampMs(b.start_time) - parseTimestampMs(a.start_time)
    );
    return { items: merged, isNew: true };
  }
  const current = existingList[idx];
  if (
    parseTimestampMs(incoming.updated_at) <
    parseTimestampMs(current.updated_at)
  ) {
    return { items: existingList, isNew: false };
  }
  const next = [...existingList];
  next[idx] = incoming;
  return { items: next, isNew: false };
}

/**
 * Insert or update a DispatchRequestResponse idempotently by `request_id`.
 */
export function upsertDispatchRequestIfNewer(
  existingList: DispatchRequestResponse[],
  incoming: DispatchRequestResponse
): { items: DispatchRequestResponse[]; isNew: boolean } {
  const idx = existingList.findIndex(
    (r) => r.request_id === incoming.request_id
  );
  if (idx === -1) {
    const merged = [incoming, ...existingList].sort(
      (a, b) =>
        parseTimestampMs(b.created_at) - parseTimestampMs(a.created_at)
    );
    return { items: merged, isNew: true };
  }
  const current = existingList[idx];
  if (
    parseTimestampMs(incoming.updated_at) <
    parseTimestampMs(current.updated_at)
  ) {
    return { items: existingList, isNew: false };
  }
  const next = [...existingList];
  next[idx] = incoming;
  return { items: next, isNew: false };
}

/**
 * Insert or update a DispatchAssignmentResponse idempotently by `dispatch_assignment_id`.
 */
export function upsertDispatchAssignmentBounded(
  existingList: DispatchAssignmentResponse[],
  incoming: DispatchAssignmentResponse,
  maxItems = 100
): { items: DispatchAssignmentResponse[]; isNew: boolean } {
  const idx = existingList.findIndex(
    (a) => a.dispatch_assignment_id === incoming.dispatch_assignment_id
  );
  if (idx !== -1) {
    const next = [...existingList];
    next[idx] = incoming;
    return { items: next, isNew: false };
  }
  const merged = [incoming, ...existingList]
    .sort(
      (a, b) => parseTimestampMs(b.decided_at) - parseTimestampMs(a.decided_at)
    )
    .slice(0, maxItems);
  return { items: merged, isNew: true };
}
