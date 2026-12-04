import type {
  AlertResponse,
  DeviceResponse,
  DriverResponse,
  MonitoringEventResponse,
  SessionResponse
} from "../types/api";

/**
 * Strictly isolated DEMO / SIMULATED datasets used ONLY when the backend is
 * unreachable and `VITE_ENABLE_DEMO_FALLBACK` is enabled.
 *
 * Every UI surface rendering these records displays an explicit `DEMO` or
 * `SIMULATED` indicator so simulated telemetry is never mistaken for physical
 * hardware sensor measurements.
 */

const NOW = Date.now();
const minsAgo = (m: number): string => new Date(NOW - m * 60_000).toISOString();

export const DEMO_DRIVERS: DriverResponse[] = [
  {
    driver_id: "demo_drv_01",
    full_name: "Rohan Deshmukh (Demo)",
    employee_code: "DEMO-101",
    phone: "+91-90000-0101",
    vehicle_id: "TRK-DEMO-04",
    shift_status: "DRIVING",
    current_monitoring_state: "NORMAL_MONITORING",
    created_at: minsAgo(240),
    updated_at: minsAgo(2)
  },
  {
    driver_id: "demo_drv_02",
    full_name: "Elena Navarro (Demo)",
    employee_code: "DEMO-102",
    phone: "+91-90000-0102",
    vehicle_id: "TRK-DEMO-09",
    shift_status: "DRIVING",
    current_monitoring_state: "FATIGUE_SUSPECTED",
    created_at: minsAgo(310),
    updated_at: minsAgo(1)
  },
  {
    driver_id: "demo_drv_03",
    full_name: "Marcus Chen (Demo)",
    employee_code: "DEMO-103",
    phone: "+91-90000-0103",
    vehicle_id: "TRK-DEMO-12",
    shift_status: "ON_DUTY",
    current_monitoring_state: "LIMITED_MONITORING",
    created_at: minsAgo(180),
    updated_at: minsAgo(4)
  },
  {
    driver_id: "demo_drv_04",
    full_name: "Ananya Kapoor (Demo)",
    employee_code: "DEMO-104",
    phone: "+91-90000-0104",
    vehicle_id: "VAN-DEMO-02",
    shift_status: "BREAK",
    current_monitoring_state: "IDLE",
    created_at: minsAgo(420),
    updated_at: minsAgo(18)
  },
  {
    driver_id: "demo_drv_05",
    full_name: "Daniel Okafor (Demo)",
    employee_code: "DEMO-105",
    phone: null,
    vehicle_id: "TRK-DEMO-15",
    shift_status: "OFF_DUTY",
    current_monitoring_state: "IDLE",
    created_at: minsAgo(600),
    updated_at: minsAgo(95)
  }
];

export const DEMO_DEVICES: DeviceResponse[] = [
  {
    device_id: "sim_dev_demo_01",
    device_type: "SIMULATED",
    firmware_version: "0.9.0-demo",
    transport: "sim://fleet-tcp",
    assigned_driver_id: "demo_drv_01",
    connection_status: "CONNECTED",
    is_simulated: true,
    lead_off_active: false,
    battery_percent: 91.0,
    battery_voltage: 4.11,
    last_seen: minsAgo(1),
    metadata_json: { source: "DEMO_FALLBACK" },
    created_at: minsAgo(240),
    updated_at: minsAgo(1)
  },
  {
    device_id: "sim_dev_demo_02",
    device_type: "SIMULATED",
    firmware_version: "0.9.0-demo",
    transport: "sim://fleet-tcp",
    assigned_driver_id: "demo_drv_02",
    connection_status: "CONNECTED",
    is_simulated: true,
    lead_off_active: false,
    battery_percent: 84.5,
    battery_voltage: 4.03,
    last_seen: minsAgo(1),
    metadata_json: { source: "DEMO_FALLBACK" },
    created_at: minsAgo(310),
    updated_at: minsAgo(1)
  },
  {
    device_id: "sim_dev_demo_03",
    device_type: "SIMULATED",
    firmware_version: "0.9.0-demo",
    transport: "sim://uart",
    assigned_driver_id: "demo_drv_03",
    connection_status: "RECONNECTING",
    is_simulated: true,
    lead_off_active: true,
    battery_percent: 62.0,
    battery_voltage: 3.84,
    last_seen: minsAgo(4),
    metadata_json: { source: "DEMO_FALLBACK" },
    created_at: minsAgo(180),
    updated_at: minsAgo(4)
  },
  {
    device_id: "sim_dev_demo_04",
    device_type: "DESKTOP_PROTOTYPE",
    firmware_version: "0.9.0-demo",
    transport: "http",
    assigned_driver_id: "demo_drv_04",
    connection_status: "DISCONNECTED",
    is_simulated: true,
    lead_off_active: false,
    battery_percent: null,
    battery_voltage: null,
    last_seen: minsAgo(25),
    metadata_json: { source: "DEMO_FALLBACK" },
    created_at: minsAgo(420),
    updated_at: minsAgo(25)
  }
];

export const DEMO_ALERTS: AlertResponse[] = [
  {
    alert_id: "demo_alt_001",
    event_id: "demo_evt_002",
    session_id: "demo_sess_02",
    driver_id: "demo_drv_02",
    device_id: "sim_dev_demo_02",
    level: "HIGH_PRIORITY",
    decision_state: "FATIGUE_SUSPECTED",
    reason: "DEMO: Sustained elevated PERCLOS corroborated across consecutive windows",
    acknowledgement_status: "UNACKNOWLEDGED",
    acknowledged_by: null,
    acknowledged_at: null,
    resolved_by: null,
    resolved_at: null,
    resolution_notes: null,
    created_at: minsAgo(2),
    updated_at: minsAgo(2)
  },
  {
    alert_id: "demo_alt_002",
    event_id: "demo_evt_003",
    session_id: "demo_sess_03",
    driver_id: "demo_drv_03",
    device_id: "sim_dev_demo_03",
    level: "WARNING",
    decision_state: "LIMITED_MONITORING",
    reason: "DEMO: ECG lead-off detected on simulated sensor channel",
    acknowledgement_status: "ACKNOWLEDGED",
    acknowledged_by: "demo_dispatcher",
    acknowledged_at: minsAgo(3),
    resolved_by: null,
    resolved_at: null,
    resolution_notes: "Checking electrode placement",
    created_at: minsAgo(5),
    updated_at: minsAgo(3)
  }
];

export const DEMO_EVENTS: MonitoringEventResponse[] = [
  {
    id: 1002,
    event_id: "demo_evt_002",
    session_id: "demo_sess_02",
    driver_id: "demo_drv_02",
    device_id: "sim_dev_demo_02",
    timestamp: minsAgo(2),
    received_at: minsAgo(2),
    window_id: "win_0014",
    window_index: 14,
    decision_state: "FATIGUE_SUSPECTED",
    alert_level: "HIGH_PRIORITY",
    explanation: "DEMO: Elevated PERCLOS and blink duration exceedance",
    contributing_modalities: ["VISION", "ECG_HRV"],
    signal_quality: { camera_status: "GOOD", ecg_status: "GOOD" },
    model_outputs: { task: "kss_binary", positive_probability: 0.84 },
    acknowledgement_status: "UNACKNOWLEDGED"
  },
  {
    id: 1001,
    event_id: "demo_evt_003",
    session_id: "demo_sess_03",
    driver_id: "demo_drv_03",
    device_id: "sim_dev_demo_03",
    timestamp: minsAgo(5),
    received_at: minsAgo(5),
    window_id: "win_0008",
    window_index: 8,
    decision_state: "LIMITED_MONITORING",
    alert_level: "WARNING",
    explanation: "DEMO: ECG lead-off active; vision fallback enabled",
    contributing_modalities: ["VISION"],
    signal_quality: { camera_status: "GOOD", ecg_status: "LEAD_OFF" },
    model_outputs: { task: "kss_binary", positive_probability: 0.41 },
    acknowledgement_status: "ACKNOWLEDGED"
  },
  {
    id: 1000,
    event_id: "demo_evt_001",
    session_id: "demo_sess_01",
    driver_id: "demo_drv_01",
    device_id: "sim_dev_demo_01",
    timestamp: minsAgo(7),
    received_at: minsAgo(7),
    window_id: "win_0021",
    window_index: 21,
    decision_state: "NORMAL_MONITORING",
    alert_level: "INFO",
    explanation: "DEMO: Baseline multimodal indicators within normal range",
    contributing_modalities: ["VISION", "ECG_HRV"],
    signal_quality: { camera_status: "GOOD", ecg_status: "GOOD" },
    model_outputs: { task: "kss_binary", positive_probability: 0.14 },
    acknowledgement_status: "UNACKNOWLEDGED"
  }
];

export const DEMO_SESSIONS: SessionResponse[] = [
  {
    session_id: "demo_sess_01",
    driver_id: "demo_drv_01",
    device_id: "sim_dev_demo_01",
    status: "ACTIVE",
    started_at: minsAgo(48),
    ended_at: null,
    summary_notes: null,
    metadata_json: { source: "DEMO_FALLBACK" }
  },
  {
    session_id: "demo_sess_02",
    driver_id: "demo_drv_02",
    device_id: "sim_dev_demo_02",
    status: "ACTIVE",
    started_at: minsAgo(36),
    ended_at: null,
    summary_notes: null,
    metadata_json: { source: "DEMO_FALLBACK" }
  },
  {
    session_id: "demo_sess_03",
    driver_id: "demo_drv_03",
    device_id: "sim_dev_demo_03",
    status: "ACTIVE",
    started_at: minsAgo(22),
    ended_at: null,
    summary_notes: null,
    metadata_json: { source: "DEMO_FALLBACK" }
  },
  {
    session_id: "demo_sess_04",
    driver_id: "demo_drv_04",
    device_id: "sim_dev_demo_04",
    status: "ENDED",
    started_at: minsAgo(150),
    ended_at: minsAgo(26),
    summary_notes: "DEMO: Scheduled rest break started",
    metadata_json: { source: "DEMO_FALLBACK" }
  }
];

export const DEMO_TELEMETRY_SERIES = [
  { window: "16:30", alertCount: 0, normalEvents: 12 },
  { window: "16:35", alertCount: 1, normalEvents: 14 },
  { window: "16:40", alertCount: 0, normalEvents: 15 },
  { window: "16:45", alertCount: 2, normalEvents: 13 },
  { window: "16:50", alertCount: 1, normalEvents: 16 },
  { window: "16:55", alertCount: 1, normalEvents: 15 }
];
