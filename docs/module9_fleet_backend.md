# DriveAlert — Module 9: Centralized Fleet Backend & Real-Time Communication

## 1. Architecture Overview

Module 9 adds a centralized **FastAPI + SQLAlchemy + WebSocket** fleet monitoring server under `src/backend/` that connects multiple DriveAlert monitoring nodes (desktop prototypes, Module 8 ESP32/simulated nodes, or synthetic fleet runners), persists compact driver/device/session/event/alert records, and broadcasts live fleet updates to connected dashboard clients over `/ws/fleet`.

```text
  [Module 6/7/8 Nodes]        [Simulated Fleet CLI]
     (DecisionEvent &            (Multi-Device
    DeviceHealthStatus)           Simulator)
            │                          │
            └──────────┬───────────────┘
                       ▼  Non-blocking HTTPS/HTTP + JSON
              src/backend/integrations.py
                       │
                       ▼
           FastAPI REST API (/api/*)
             ├── Service Layer (src/backend/services/)
             │     ├── DriverService
             │     ├── DeviceService
             │     ├── MonitoringService (idempotent event_id)
             │     └── AlertService (manager-authorized ack/resolve)
             ├── SQLAlchemy 2.x ORM (src/backend/models.py)
             │     └── SQLite (data/backend/drivealert_fleet.db)
             │         or PostgreSQL via DRIVEALERT_DATABASE_URL
             └── FleetWebSocketManager (/ws/fleet)
                   ├── Bounded per-client asyncio.Queue
                   ├── Heartbeat ping/pong & stale reaping
                   └── Fault-isolated live broadcasts
```

### Design Boundaries
- **Upstream Isolation:** Modules 2–8 source packages (`src/vision`, `src/ecg`, `src/data`, `src/ml`, `src/inference`, `src/realtime`, `src/decision`, `src/embedded`) remain unmodified. Integration happens externally through `src/backend/integrations.py`.
- **No Raw Media Persistence:** Raw camera frames (`raw_frame`, `frame_bytes`, `frame_data`, `video_frame`, `image_bytes`) and raw ECG waveforms (`raw_ecg`, `ecg_waveform`, `ecg_samples`, `raw_ecg_samples`) are rejected at validation time (`422`) and never stored or broadcast.
- **No Frontend / Scheduling Scope Creep:** React fleet UI (Module 10) and shift scheduling / smart dispatch (Module 11) are excluded.

---

## 2. Configuration & Database Portability

Configuration lives in [`configs/backend.yaml`](../configs/backend.yaml) and loads via `src/backend/config.py`:

| Setting | Default | Environment Override |
|---|---|---|
| `server.host` | `127.0.0.1` | `--host` CLI flag |
| `server.port` | `8000` | `--port` CLI flag |
| `server.cors_origins` | `["http://localhost:5173", "http://localhost:3000"]` | Config file |
| `server.manager_token_env_var` | `DRIVEALERT_MANAGER_TOKEN` | Set env var for Bearer token auth |
| `database.url` | `sqlite:///./data/backend/drivealert_fleet.db` | `DRIVEALERT_DATABASE_URL` |
| `websocket.heartbeat_interval_sec` | `20.0` | Config file |
| `websocket.stale_connection_sec` | `65.0` | Config file |
| `websocket.max_pending_events` | `100` | Config file |

### Database Tables (`src/backend/models.py`)
All timestamps are normalized to UTC (`timezone.utc`):
1. `drivers`: `driver_id` (PK), `full_name`, `employee_code` (unique, indexed), `phone`, `vehicle_id`, `shift_status`, `current_monitoring_state`, `created_at`, `updated_at`.
2. `devices`: `device_id` (PK), `device_type`, `firmware_version`, `transport`, `assigned_driver_id` (FK -> `drivers.driver_id`), `connection_status`, `is_simulated`, `lead_off_active`, `battery_percent`, `battery_voltage`, `last_seen`, `metadata_json`, `created_at`, `updated_at`.
3. `monitoring_sessions`: `session_id` (PK), `driver_id` (FK), `device_id` (FK), `status` (`ACTIVE`/`ENDED`/`INTERRUPTED`), `started_at`, `ended_at`, `summary_notes`, `metadata_json`.
4. `monitoring_events`: `id` (PK), `event_id` (unique, indexed for idempotency), `session_id` (FK), `driver_id` (FK), `device_id` (FK), `timestamp`, `received_at`, `window_id`, `window_index`, `decision_state`, `alert_level`, `explanation`, `contributing_modalities`, `signal_quality`, `model_outputs`, `acknowledgement_status`.
5. `alerts`: `alert_id` (PK), `event_id` (FK, unique), `session_id` (FK), `driver_id` (FK), `device_id` (FK), `level`, `decision_state`, `reason`, `acknowledgement_status` (`UNACKNOWLEDGED`/`ACKNOWLEDGED`/`RESOLVED`), `acknowledged_by`, `acknowledged_at`, `resolved_by`, `resolved_at`, `resolution_notes`, `created_at`, `updated_at`.

### Migrating to PostgreSQL
Set `DRIVEALERT_DATABASE_URL` before launching Uvicorn (no ORM or route changes required):
```bash
export DRIVEALERT_DATABASE_URL="postgresql+psycopg://drivealert:<password>@localhost:5432/drivealert_fleet"
.venv/bin/python -m src.backend --config configs/backend.yaml
```

---

## 3. REST API Reference

Interactive OpenAPI docs are automatically exposed at `/docs` and `/redoc`.

- **Health**
  - `GET /api/health` — Database readiness (`SELECT 1`), WebSocket subscriber count, UTC timestamp.
- **Drivers**
  - `GET /api/drivers` — Paginated driver list (`shift_status`, `limit`, `offset`).
  - `POST /api/drivers` — Create driver (`409` on duplicate `employee_code`).
  - `GET /api/drivers/{driver_id}` — Driver lookup (`404` if missing).
  - `PATCH /api/drivers/{driver_id}` — Update driver metadata, `shift_status`, or monitoring state.
- **Devices**
  - `GET /api/devices` — Paginated device list (`connection_status`, `limit`, `offset`).
  - `POST /api/devices/register` — Register or refresh device metadata (`201` created / `200` updated).
  - `GET /api/devices/{device_id}` — Device lookup.
  - `POST /api/devices/{device_id}/heartbeat` — Record connection state, `lead_off_active`, battery telemetry, `last_seen`.
  - `PATCH /api/devices/{device_id}/assignment` — Assign or unassign `driver_id`.
- **Sessions**
  - `POST /api/sessions/start` — Start an active monitoring session linking optional `driver_id` & `device_id`.
  - `POST /api/sessions/{session_id}/end` — End an active session (`409` if already ended).
  - `GET /api/sessions` / `GET /api/sessions/{session_id}` — Query sessions.
- **Monitoring Telemetry**
  - `POST /api/monitoring/events` — Idempotent ingestion of Module 7 `DecisionEvent` payloads by `event_id` (`201` created / `200` with `deduplicated: true` on replay). Auto-creates linked `Alert` when `alert_level` is `WARNING`, `HIGH_PRIORITY`, or `SYSTEM`, or `active_alert` is present.
  - `GET /api/monitoring/events` — Paginated & filtered (`driver_id`, `device_id`, `session_id`, `alert_level`, `decision_state`, `since`, `until`, `limit`, `offset`).
  - `GET /api/monitoring/events/{event_id}` — Single event lookup.
- **Alerts & Authorization**
  - `GET /api/alerts` / `GET /api/alerts/{alert_id}` — Query alert records (`acknowledgement_status`, `level`, `driver_id`, `device_id`, `session_id`).
  - `POST /api/alerts/{alert_id}/acknowledge` — Manager-only transition to `ACKNOWLEDGED`.
  - `POST /api/alerts/{alert_id}/resolve` — Manager-only transition to `RESOLVED`.

### Security & Authorization Notes
- Both `acknowledge` and `resolve` pass through `require_manager_authorization` (`src/backend/dependencies.py`).
- Any caller presenting `X-Client-Role: device` is **unconditionally rejected (`403 Forbidden`)**, even in local prototype mode.
- When `DRIVEALERT_MANAGER_TOKEN` is configured, callers must supply `Authorization: Bearer <token>` or `X-Manager-Token: <token>`. When unset for local development, callers must explicitly pass `X-Client-Role: manager`.
- In production, always enable HTTPS/TLS (reverse proxy / Uvicorn TLS), set a strong `DRIVEALERT_MANAGER_TOKEN`, and add per-device client credentials.

---

## 4. Real-Time WebSocket Contract (`/ws/fleet`)

All broadcast frames share the envelope:
```json
{
  "event_type": "fatigue_alert_created",
  "timestamp": "2026-12-04T11:25:00.123456+00:00",
  "data": { "...": "..." }
}
```

Supported `event_type` values:
- `device_connected`
- `device_disconnected`
- `driver_status_updated`
- `monitoring_event`
- `fatigue_alert_created`
- `alert_acknowledged`
- `alert_resolved`
- `session_started`
- `session_ended`
- `heartbeat` / `pong` (client text `"ping"` receives `"pong"`)

Broadcast delivery uses bounded per-client `asyncio.Queue(maxsize=100)` buffers and per-client send timeouts so slow or disconnected dashboard sockets never block database persistence or healthy subscribers.

---

## 5. Integration & Local Simulation Commands

### Start Backend Server
```bash
.venv/bin/python -m src.backend --config configs/backend.yaml
```

### Run Multi-Device Fleet Simulator (Against Running Server)
```bash
.venv/bin/python -m src.backend.simulator --base-url http://127.0.0.1:8000 --devices 3 --cycles 5 --interval-sec 0.2
```

### Module 6/7/8 Runtime Attachment
```python
from src.backend.integrations import BackendHTTPClient, BackendTelemetryPublisher

client = BackendHTTPClient(base_url="http://127.0.0.1:8000")
publisher = BackendTelemetryPublisher(client)
publisher.start()
publisher.attach_decision_engine(decision_engine, driver_id="drv_001", device_id="dev_001")
```
