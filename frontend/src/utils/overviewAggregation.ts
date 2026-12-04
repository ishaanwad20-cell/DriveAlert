import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api.ts";

export interface OverviewKpiSummary {
  registeredDriversTotal: number;
  driversSampled: number;
  driversOnDutyOrDriving: number;
  driversDriving: number;
  registeredDevicesTotal: number;
  devicesSampled: number;
  connectedDevices: number;
  reconnectingDevices: number;
  disconnectedDevices: number;
  errorDevices: number;
  leadOffDevices: number;
  simulatedDevices: number;
  physicalDevices: number;
  activeSessionsTotal: number;
  openAlertsCount: number;
  unacknowledgedAlertsCount: number;
  acknowledgedAlertsCount: number;
  alertsTotal: number;
}

export interface ActivityTimeBucket {
  bucketIso: string;
  label: string;
  normalEvents: number;
  warningEvents: number;
  highPriorityOrSystemEvents: number;
  totalEvents: number;
}

export interface ActivityChartSeries {
  buckets: ActivityTimeBucket[];
  rangeLabel: string;
  isPartialSample: boolean;
  totalAvailableOnServer: number;
  sampledCount: number;
}

export type ActivityCategory =
  | "HIGH_PRIORITY_ALERT"
  | "FATIGUE_WARNING"
  | "SYSTEM_FAILURE"
  | "ALERT_ACKNOWLEDGED"
  | "ALERT_RESOLVED"
  | "SESSION_STARTED"
  | "SESSION_ENDED"
  | "DEVICE_DISCONNECTED"
  | "MONITORING_EVENT";

export interface ActivityFeedItem {
  id: string;
  timestamp: string;
  timestampMs: number;
  category: ActivityCategory;
  severity: "INFO" | "WARNING" | "HIGH_PRIORITY" | "SYSTEM";
  title: string;
  description: string;
  driverLabel: string | null;
  deviceLabel: string | null;
}

function parseMs(iso: string | null | undefined): number | null {
  if (!iso) {
    return null;
  }
  const ms = new Date(iso).getTime();
  return Number.isNaN(ms) ? null : ms;
}

function formatTimeBucketLabel(ms: number, includeDate: boolean): string {
  const date = new Date(ms);
  if (includeDate) {
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false
    }).format(date);
  }
  return new Intl.DateTimeFormat("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false
  }).format(date);
}

/**
 * Compute KPI and device breakdown counters strictly from available API payloads.
 */
export function computeOverviewKpis(params: {
  drivers: DriverResponse[];
  driversTotal: number;
  devices: DeviceResponse[];
  devicesTotal: number;
  activeSessionsTotal: number;
  alerts: AlertResponse[];
  alertsTotal: number;
}): OverviewKpiSummary {
  const {
    drivers,
    driversTotal,
    devices,
    devicesTotal,
    activeSessionsTotal,
    alerts,
    alertsTotal
  } = params;

  let driversDriving = 0;
  let driversOnDutyOrDriving = 0;
  for (const drv of drivers) {
    const shift = (drv.shift_status || "").toUpperCase();
    if (shift === "DRIVING") {
      driversDriving += 1;
      driversOnDutyOrDriving += 1;
    } else if (shift === "ON_DUTY") {
      driversOnDutyOrDriving += 1;
    }
  }

  let connectedDevices = 0;
  let reconnectingDevices = 0;
  let disconnectedDevices = 0;
  let errorDevices = 0;
  let leadOffDevices = 0;
  let simulatedDevices = 0;
  let physicalDevices = 0;

  for (const dev of devices) {
    const conn = (dev.connection_status || "").toUpperCase();
    if (conn === "CONNECTED") connectedDevices += 1;
    else if (conn === "RECONNECTING") reconnectingDevices += 1;
    else if (conn === "DISCONNECTED") disconnectedDevices += 1;
    else if (conn === "ERROR") errorDevices += 1;

    if (dev.lead_off_active) leadOffDevices += 1;
    if (dev.is_simulated) simulatedDevices += 1;
    else physicalDevices += 1;
  }

  let openAlertsCount = 0;
  let unacknowledgedAlertsCount = 0;
  let acknowledgedAlertsCount = 0;

  for (const alert of alerts) {
    const ack = (alert.acknowledgement_status || "").toUpperCase();
    if (ack !== "RESOLVED") {
      openAlertsCount += 1;
    }
    if (ack === "UNACKNOWLEDGED") {
      unacknowledgedAlertsCount += 1;
    } else if (ack === "ACKNOWLEDGED") {
      acknowledgedAlertsCount += 1;
    }
  }

  return {
    registeredDriversTotal: driversTotal,
    driversSampled: drivers.length,
    driversOnDutyOrDriving,
    driversDriving,
    registeredDevicesTotal: devicesTotal,
    devicesSampled: devices.length,
    connectedDevices,
    reconnectingDevices,
    disconnectedDevices,
    errorDevices,
    leadOffDevices,
    simulatedDevices,
    physicalDevices,
    activeSessionsTotal,
    openAlertsCount,
    unacknowledgedAlertsCount,
    acknowledgedAlertsCount,
    alertsTotal
  };
}

/**
 * Aggregate monitoring events chronologically into time buckets without
 * inventing synthetic filler intervals.
 */
export function aggregateMonitoringEventsChart(
  events: MonitoringEventResponse[],
  totalAvailableOnServer: number
): ActivityChartSeries {
  const validEvents = events
    .map((event) => ({ event, ms: parseMs(event.timestamp) }))
    .filter(
      (item): item is { event: MonitoringEventResponse; ms: number } =>
        item.ms !== null
    )
    .sort((a, b) => a.ms - b.ms);

  if (validEvents.length === 0) {
    return {
      buckets: [],
      rangeLabel: "No recorded event timestamps",
      isPartialSample: false,
      totalAvailableOnServer,
      sampledCount: 0
    };
  }

  const minMs = validEvents[0].ms;
  const maxMs = validEvents[validEvents.length - 1].ms;
  const spanMs = Math.max(0, maxMs - minMs);

  // Choose bucket granularity dynamically from the actual observed span.
  let stepMs = 60_000; // 1 min for short runs/simulator bursts
  if (spanMs > 24 * 3_600_000) {
    stepMs = 3_600_000; // 1 hour
  } else if (spanMs > 3 * 3_600_000) {
    stepMs = 15 * 60_000; // 15 min
  } else if (spanMs > 30 * 60_000) {
    stepMs = 5 * 60_000; // 5 min
  }

  const includeDate = spanMs > 18 * 3_600_000;
  const bucketMap = new Map<number, ActivityTimeBucket>();

  for (const { event, ms } of validEvents) {
    const bucketKey = Math.floor(ms / stepMs) * stepMs;
    let bucket = bucketMap.get(bucketKey);
    if (!bucket) {
      bucket = {
        bucketIso: new Date(bucketKey).toISOString(),
        label: formatTimeBucketLabel(bucketKey, includeDate),
        normalEvents: 0,
        warningEvents: 0,
        highPriorityOrSystemEvents: 0,
        totalEvents: 0
      };
      bucketMap.set(bucketKey, bucket);
    }

    const level = (event.alert_level || "INFO").toUpperCase();
    if (level === "HIGH_PRIORITY" || level === "SYSTEM") {
      bucket.highPriorityOrSystemEvents += 1;
    } else if (level === "WARNING") {
      bucket.warningEvents += 1;
    } else {
      bucket.normalEvents += 1;
    }
    bucket.totalEvents += 1;
  }

  const buckets = Array.from(bucketMap.entries())
    .sort((a, b) => a[0] - b[0])
    .map(([, bucket]) => bucket);

  const rangeLabel =
    minMs === maxMs
      ? formatTimeBucketLabel(minMs, true)
      : `${formatTimeBucketLabel(minMs, includeDate)} → ${formatTimeBucketLabel(
          maxMs,
          includeDate
        )}`;

  return {
    buckets,
    rangeLabel,
    isPartialSample: totalAvailableOnServer > events.length,
    totalAvailableOnServer,
    sampledCount: validEvents.length
  };
}

/**
 * Derive a chronologically ordered (newest-first) fleet activity feed from real
 * monitoring events, alerts (ack/resolve), sessions, and disconnected devices.
 */
export function buildRecentActivityFeed(params: {
  events: MonitoringEventResponse[];
  alerts: AlertResponse[];
  sessions: SessionResponse[];
  devices: DeviceResponse[];
  driverLookup: Record<string, DriverResponse>;
  maxItems?: number;
}): ActivityFeedItem[] {
  const {
    events,
    alerts,
    sessions,
    devices,
    driverLookup,
    maxItems = 12
  } = params;

  const resolveDriverLabel = (driverId: string | null): string | null => {
    if (!driverId) return null;
    const drv = driverLookup[driverId];
    return drv ? `${drv.full_name} (${drv.employee_code})` : driverId;
  };

  const items: ActivityFeedItem[] = [];

  for (const ev of events) {
    const ms = parseMs(ev.timestamp);
    if (ms === null) continue;
    const level = (ev.alert_level || "INFO").toUpperCase();
    const state = (ev.decision_state || "MONITORING_EVENT").toUpperCase();

    let category: ActivityCategory = "MONITORING_EVENT";
    let severity: ActivityFeedItem["severity"] = "INFO";
    let title = `Decision: ${state.replace(/_/g, " ")}`;

    if (level === "HIGH_PRIORITY") {
      category = "HIGH_PRIORITY_ALERT";
      severity = "HIGH_PRIORITY";
      title = `High-priority state: ${state.replace(/_/g, " ")}`;
    } else if (level === "SYSTEM" || state === "SENSOR_UNAVAILABLE") {
      category = "SYSTEM_FAILURE";
      severity = "SYSTEM";
      title = `System / sensor state: ${state.replace(/_/g, " ")}`;
    } else if (level === "WARNING" || state === "LIMITED_MONITORING") {
      category = "FATIGUE_WARNING";
      severity = "WARNING";
      title = `Monitoring warning: ${state.replace(/_/g, " ")}`;
    }

    items.push({
      id: `ev-${ev.event_id}`,
      timestamp: ev.timestamp,
      timestampMs: ms,
      category,
      severity,
      title,
      description:
        ev.explanation ||
        `Modalities: ${ev.contributing_modalities.join(", ") || "none"}`,
      driverLabel: resolveDriverLabel(ev.driver_id),
      deviceLabel: ev.device_id
    });
  }

  for (const alert of alerts) {
    if (alert.acknowledged_at) {
      const ackMs = parseMs(alert.acknowledged_at);
      if (ackMs !== null) {
        items.push({
          id: `ack-${alert.alert_id}`,
          timestamp: alert.acknowledged_at,
          timestampMs: ackMs,
          category: "ALERT_ACKNOWLEDGED",
          severity: "INFO",
          title: "Alert acknowledged",
          description: `${alert.alert_id} acknowledged by ${
            alert.acknowledged_by || "manager"
          }`,
          driverLabel: resolveDriverLabel(alert.driver_id),
          deviceLabel: alert.device_id
        });
      }
    }
    if (alert.resolved_at) {
      const resMs = parseMs(alert.resolved_at);
      if (resMs !== null) {
        items.push({
          id: `res-${alert.alert_id}`,
          timestamp: alert.resolved_at,
          timestampMs: resMs,
          category: "ALERT_RESOLVED",
          severity: "INFO",
          title: "Alert resolved",
          description: `${alert.alert_id} resolved by ${
            alert.resolved_by || "manager"
          }${alert.resolution_notes ? ` — ${alert.resolution_notes}` : ""}`,
          driverLabel: resolveDriverLabel(alert.driver_id),
          deviceLabel: alert.device_id
        });
      }
    }
  }

  for (const sess of sessions) {
    const startMs = parseMs(sess.started_at);
    if (startMs !== null) {
      items.push({
        id: `sess-start-${sess.session_id}`,
        timestamp: sess.started_at,
        timestampMs: startMs,
        category: "SESSION_STARTED",
        severity: "INFO",
        title: "Monitoring session started",
        description: `Session ${sess.session_id} (${sess.status})`,
        driverLabel: resolveDriverLabel(sess.driver_id),
        deviceLabel: sess.device_id
      });
    }
    if (sess.ended_at) {
      const endMs = parseMs(sess.ended_at);
      if (endMs !== null) {
        items.push({
          id: `sess-end-${sess.session_id}`,
          timestamp: sess.ended_at,
          timestampMs: endMs,
          category: "SESSION_ENDED",
          severity: "INFO",
          title: "Monitoring session ended",
          description: sess.summary_notes
            ? `${sess.session_id} — ${sess.summary_notes}`
            : `Session ${sess.session_id} (${sess.status})`,
          driverLabel: resolveDriverLabel(sess.driver_id),
          deviceLabel: sess.device_id
        });
      }
    }
  }

  for (const dev of devices) {
    const conn = (dev.connection_status || "").toUpperCase();
    if (conn === "DISCONNECTED" || conn === "ERROR") {
      const ts = dev.last_seen || dev.updated_at;
      const ms = parseMs(ts);
      if (ms !== null) {
        items.push({
          id: `dev-conn-${dev.device_id}-${conn}`,
          timestamp: ts,
          timestampMs: ms,
          category: "DEVICE_DISCONNECTED",
          severity: conn === "ERROR" ? "SYSTEM" : "WARNING",
          title:
            conn === "ERROR"
              ? "Device reported error state"
              : "Device disconnected",
          description: `${dev.device_id} (${dev.device_type}) transport ${dev.transport}`,
          driverLabel: resolveDriverLabel(dev.assigned_driver_id),
          deviceLabel: dev.device_id
        });
      }
    }
  }

  return items
    .sort((a, b) => b.timestampMs - a.timestampMs)
    .slice(0, maxItems);
}
