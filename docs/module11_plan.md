# DriveAlert — Module 11 Plan: Shift Management & Intelligent Driver Dispatch

**Created:** Stage 1 (Architecture Audit & Design Plan)  
**Target Modules:** Module 9 Backend Extensions (`src/backend/`), Prototype Dispatch Policy (`configs/dispatch_policy.yaml`), Module 10/11 Frontend (`frontend/src/`), Validation Tests (`tests/`), Documentation (`docs/`).

---

## 1. Initial Architecture Audit Findings

### 1.1 Existing Backend Schema & Constraints (`src/backend/`)
Inspected [models.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/models.py), [schemas.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/schemas.py), [database.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/database.py), [dependencies.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/dependencies.py), and [websocket_manager.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/services/websocket_manager.py):
- **Existing Tables:** `drivers`, `devices`, `monitoring_sessions`, `monitoring_events`, `alerts`.
- **Existing `Driver.shift_status`:** Represents instantaneous driver duty state (`OFF_DUTY`, `ON_DUTY`, `DRIVING`, `BREAK`). It does **not** track scheduled shift intervals, break schedules, attendance check-in/check-out, rest intervals, or overlapping shift assignments. Preserving `Driver.shift_status` intact avoids breaking Modules 9–10.
- **Database Compatibility:** SQLite (`PRAGMA foreign_keys=ON`) in local development and PostgreSQL support via `DRIVEALERT_DATABASE_URL`. Because existing SQLite databases will not alter columns in-place via `Base.metadata.create_all`, optional dispatch-oriented driver attributes (operational employment status, qualifications) should live in an additive companion table (`driver_operational_profiles`) rather than altering existing `drivers` columns.
- **Authorization:** `require_manager_authorization` (`dependencies.py`) rejects `X-Client-Role: device` (`403`) and validates `DRIVEALERT_MANAGER_TOKEN` Bearer / `X-Manager-Token` or `X-Client-Role: manager`. Module 11 mutating actions (shift edits, check-in/out, driver assignment, dispatch confirmation, overrides) reuse `require_manager_authorization` consistently.
- **WebSocket Envelope:** `FleetWebSocketManager.build_envelope(event_type, data)` broadcasts `{ "event_type": str, "timestamp": iso8601_utc, "data": dict }` via thread-safe `broadcast_from_sync(...)`.

### 1.2 Existing Frontend Architecture (`frontend/src/`)
Inspected [App.tsx](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/App.tsx), [ShiftManagementPage.tsx](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/pages/ShiftManagementPage.tsx), [SmartDispatchPage.tsx](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/pages/SmartDispatchPage.tsx), [OverviewPage.tsx](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/pages/OverviewPage.tsx), [websocket.ts](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/types/websocket.ts), and [useOverviewSnapshot.ts](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/hooks/useOverviewSnapshot.ts):
- Routes `/shifts` and `/dispatch` currently render `PlaceholderModulePage`.
- `FleetRealtimeProvider` (`FleetRealtimeContext.tsx`) shares one WebSocket connection across the SPA. `parseFleetWebSocketMessage` strictly whitelists `KNOWN_EVENT_TYPES` and drops unknown events — therefore all Module 11 event types must be added cleanly to `websocket.ts` and handled with deduplication in hooks.
- `apiClient.ts` already exports `buildManagerHeaders()` (`X-Client-Role: manager` / optional Bearer token).

---

## 2. Additive Data Model Design (`src/backend/models.py`)

Zero breaking alterations to existing `drivers`, `devices`, `monitoring_sessions`, `monitoring_events`, or `alerts` tables:

1. **`driver_operational_profiles` (`DriverOperationalProfile`)** *(optional companion profile, auto-defaulted when absent)*:
   - `driver_id` (PK + FK -> `drivers.driver_id` CASCADE)
   - `employment_status` (`ACTIVE`, `ON_LEAVE`, `SUSPENDED`, `INACTIVE` — default `ACTIVE`)
   - `qualifications_json` (JSON list of strings, e.g., `["STANDARD", "HEAVY_TRUCK", "NIGHT_HAUL"]`)
   - `home_base`, `notes`, `updated_at`
2. **`shifts` (`Shift`)**:
   - `shift_id` (PK, `String(64)`)
   - `shift_name` (`String(140)`)
   - `start_time` (`DateTime(timezone=True)`, indexed)
   - `end_time` (`DateTime(timezone=True)`, indexed)
   - `status` (`SCHEDULED`, `ACTIVE`, `COMPLETED`, `CANCELLED`, indexed)
   - `required_drivers` (`Integer`, default `1`)
   - `vehicle_id` (`String(64)`, nullable)
   - `required_qualification` (`String(64)`, nullable)
   - `break_schedule` (`JSON`: `[{ "break_id": str, "label": str, "start_time": iso, "end_time": iso }]`)
   - `notes` (`Text`, nullable), `created_at`, `updated_at`
3. **`shift_assignments` (`ShiftAssignment`)**:
   - `assignment_id` (PK, `String(64)`)
   - `shift_id` (FK -> `shifts.shift_id` CASCADE, indexed)
   - `driver_id` (FK -> `drivers.driver_id` CASCADE, indexed)
   - `assignment_status` (`ASSIGNED`, `CHECKED_IN`, `CHECKED_OUT`, `UNASSIGNED`, `NO_SHOW`, indexed)
   - `assigned_at`, `checked_in_at`, `checked_out_at`, `assigned_by`, `notes`, `created_at`, `updated_at`
   - Indexed on `(driver_id, assignment_status)` and `(shift_id, driver_id)` for fast conflict queries & concurrency enforcement.
4. **`dispatch_requests` (`DispatchRequest`)**:
   - `request_id` (PK, `String(64)`)
   - `title` (`String(160)`), `route_description` (`Text`)
   - `vehicle_id` (`String(64)`, nullable), `required_qualification` (`String(64)`, nullable)
   - `scheduled_start`, `scheduled_end` (`DateTime(timezone=True)`, indexed)
   - `priority` (`LOW`, `NORMAL`, `HIGH`, `URGENT`)
   - `status` (`OPEN`, `ASSIGNED`, `CANCELLED`, `COMPLETED`, indexed)
   - `assigned_driver_id` (FK -> `drivers.driver_id` SET NULL, nullable, indexed)
   - `assigned_at`, `created_by`, `idempotency_key` (`String(96)`, unique nullable), `notes`, `created_at`, `updated_at`
5. **`dispatch_assignments` (`DispatchAssignment`)**:
   - `dispatch_assignment_id` (PK, `String(64)`)
   - `request_id` (FK -> `dispatch_requests.request_id` CASCADE, indexed)
   - `driver_id` (FK -> `drivers.driver_id` CASCADE, indexed)
   - `decision_type` (`CONFIRMED`, `OVERRIDDEN`, `CANCELLED`)
   - `status` (`ACTIVE`, `RELEASED`, `COMPLETED`, indexed)
   - `recommended_rank` (`Integer`, nullable), `recommendation_score` (`Float`, nullable)
   - `was_top_recommendation` (`Boolean`)
   - `override_reason` (`Text`, nullable)
   - `safety_review_acknowledged` (`Boolean`, default `False`)
   - `explanation_summary` (`Text`), `factor_breakdown` (`JSON`)
   - `decided_by`, `decided_at`, `idempotency_key` (`String(96)`, unique nullable), `created_at`

---

## 3. Operational Separation & Configurable Policy (`configs/dispatch_policy.yaml`)

Explicitly labeled **"Prototype Operational Policy Settings — Not Legally Certified Hours-of-Service Regulations"**:
- `min_rest_between_shifts_minutes: 480` (8h prototype default, configurable)
- `max_shift_duration_minutes: 720` (12h prototype default, configurable)
- `check_in_grace_minutes: 15` (minutes past `shift.start_time` before flagging missing check-in)
- `monitoring_freshness_window_sec: 300` (5 min freshness check for monitoring telemetry)
- `block_on_insufficient_rest: true` (whether policy excludes rest-violating drivers or warns)
- `require_manager_safety_review_ack: true` (unresolved high-priority / recent fatigue alerts require explicit manager safety review confirmation before dispatch; **never** automatically marks a driver medically/legally unfit)
- `scoring_weights`: transparent rule-based sum (`shift_availability: 25`, `rest_compliance: 20`, `workload_balance: 15`, `device_health: 15`, `assignment_history: 15`, `safety_review: 10`).

Each driver availability evaluation separates all 6 dimensions cleanly:
`employment_status`, `duty_status`, `shift_status`, `device_status`, `monitoring_status`, `safety_review_status`.

---

## 4. API Surface (`src/backend/api/shifts.py`, `src/backend/api/dispatch.py`)

### Shifts & Availability
- `GET /api/shifts` — paginated list with `status`, `driver_id`, `from_time`, `to_time`
- `POST /api/shifts` — create shift with validated timezone-aware times and break schedule (manager auth)
- `GET /api/shifts/{shift_id}` — full shift detail + assigned drivers + coverage %
- `PATCH /api/shifts/{shift_id}` — update times/breaks/status/notes with overlap checks against assigned drivers (manager auth)
- `POST /api/shifts/{shift_id}/assignments` — assign driver atomically with overlap rejection (`409`) (manager auth)
- `DELETE /api/shifts/{shift_id}/assignments/{driver_id}` — unassign driver cleanly (manager auth)
- `POST /api/shifts/{shift_id}/check-in` — record check-in time & sync driver operational status cleanly (manager auth)
- `POST /api/shifts/{shift_id}/check-out` — record check-out time (manager auth)
- `GET /api/shifts/analytics/summary` — utilization, coverage %, active/scheduled/completed/cancelled counts, missed check-ins
- `GET /api/availability` & `GET /api/availability/{driver_id}` — full 6-layer availability assessment & operational summary

### Smart Dispatch
- `GET /api/dispatch/policy` — inspect active prototype dispatch policy & rule weights
- `GET /api/dispatch/requests` — list dispatch requests (`status`, `priority`, pagination)
- `POST /api/dispatch/requests` — idempotent dispatch request creation (manager auth)
- `GET /api/dispatch/requests/{request_id}/recommendations` — deterministic rule-based ranking + human-readable factor explanations + excluded driver reasons (also broadcasts `dispatch_recommendation_generated` when explicitly evaluated)
- `POST /api/dispatch/requests/{request_id}/confirm` — transactional confirmation (top recommendation or non-top override with mandatory `override_reason`; optional `safety_review_acknowledged`; blocks concurrent double-booking / overlapping assignment via transactional locking; supports idempotency key; broadcasts `dispatch_assignment_confirmed` or `dispatch_assignment_overridden`)
- `GET /api/dispatch/history` — searchable assignment & override audit trail
- `GET /api/dispatch/analytics/summary` — unassigned requests, pending safety reviews, override rate, confirmation metrics

---

## 5. WebSocket Events (`/ws/fleet`)

Canonical `{ event_type, timestamp, data }` envelopes for all 11 Module 11 events:
- `shift_created`, `shift_updated`, `shift_started`, `shift_completed`
- `driver_checked_in`, `driver_checked_out`, `driver_assignment_changed`
- `dispatch_request_created`, `dispatch_recommendation_generated`, `dispatch_assignment_confirmed`, `dispatch_assignment_overridden`

Frontend `websocket.ts`, `FleetOverview`, `ShiftManagementPage`, and `SmartDispatchPage` subscribe via `FleetRealtimeProvider` with ID-based deduplication so duplicate events never create duplicate entries or inflate KPI counters.

---

## 6. Stage Execution Roadmap

1. **Stage 1:** Audit + `docs/module11_plan.md` *(complete upon writing this document)*.
2. **Stage 2:** `configs/dispatch_policy.yaml`, config loader updates, SQLAlchemy models, Pydantic schemas, and Shift CRUD / conflict / check-in service.
3. **Stage 3:** `api/shifts.py` endpoints + Shift backend tests (`tests/test_module11_shifts.py`).
4. **Stage 4:** Driver Availability Engine + Rule-Based Explainable Dispatch Engine (`src/backend/services/availability_service.py`, `src/backend/services/dispatch_service.py`).
5. **Stage 5:** Dispatch APIs, transactional concurrency locking, idempotency, WebSocket broadcasts, and Dispatch/Concurrency/WS tests (`tests/test_module11_dispatch.py`).
6. **Stage 6:** Frontend services, hooks, types, `/shifts` and `/dispatch` pages matching the dark DriveAlert dashboard UI.
7. **Stage 7:** Fleet Overview (`/overview`) operational KPIs + live `/ws/fleet` reducers + frontend unit tests + `tsc`/`vite build`.
8. **Stage 8:** Full Python + Frontend regression sweep, live API/WS check, and completion of `docs/module11_architecture.md`, `docs/module11_dispatch_logic.md`, and `docs/module11_validation_report.md`.
