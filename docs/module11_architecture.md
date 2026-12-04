# DriveAlert — Module 11 Architecture: Shift Management & Intelligent Driver Dispatch

**Integrates:** Module 9 FastAPI + SQLAlchemy Fleet Backend, `/ws/fleet` WebSocket Bus, Module 10 Fleet Dashboard (`OverviewPage`, `ShiftManagementPage`, `SmartDispatchPage`).

---

## 1. Architectural Principles

1. **Zero Breaking Changes to Modules 2–9:** Existing tables (`drivers`, `devices`, `monitoring_sessions`, `monitoring_events`, `alerts`), Pydantic schemas, and REST/WebSocket endpoints remain backward-compatible.
2. **Strict Separation of Operational Concerns:**
   - **Employment Status** (`DriverOperationalProfile.employment_status`: `ACTIVE`, `ON_LEAVE`, `SUSPENDED`, `INACTIVE`)
   - **Duty Status** (`Driver.shift_status`: `OFF_DUTY`, `ON_DUTY`, `DRIVING`, `BREAK`)
   - **Shift Status** (`Shift` + `ShiftAssignment` + scheduled breaks + check-in/out attendance)
   - **Device Status** (`Device.connection_status`, `lead_off_active`)
   - **Monitoring Status** (`MonitoringSession` active/ended + `MonitoringEvent` timestamp freshness)
   - **Safety Review Status** (unresolved `Alert` records — flagged for manager review without auto-declaring a driver unfit)
3. **Manager Authorization & Privacy:** Mutating operations (`POST/PATCH/DELETE /api/shifts*`, `PATCH /api/availability/*/profile`, `POST /api/dispatch/*`) enforce `require_manager_authorization` (`X-Client-Role: manager` or `DRIVEALERT_MANAGER_TOKEN`), rejecting `X-Client-Role: device` (`403 Forbidden`). No raw media frames or ECG waveforms ever enter dispatch or shift tables.

---

## 2. Database Schema Extensions (`src/backend/models.py`)

| Table | ORM Class | Key Columns & Constraints |
|---|---|---|
| `driver_operational_profiles` | `DriverOperationalProfile` | `driver_id` (PK, FK `drivers.driver_id` `CASCADE`), `employment_status`, `qualifications_json` (JSON list), `home_base`, `notes`, `updated_at` |
| `shifts` | `Shift` | `shift_id` (PK), `shift_name`, `start_time` (UTC), `end_time` (UTC), `status` (`SCHEDULED`/`ACTIVE`/`COMPLETED`/`CANCELLED`), `required_drivers`, `vehicle_id`, `required_qualification`, `break_schedule` (JSON), `ix_shifts_status_window` |
| `shift_assignments` | `ShiftAssignment` | `assignment_id` (PK), `shift_id` (FK `CASCADE`), `driver_id` (FK `CASCADE`), `assignment_status` (`ASSIGNED`/`CHECKED_IN`/`CHECKED_OUT`/`UNASSIGNED`/`NO_SHOW`), `checked_in_at`, `checked_out_at`, `ix_shift_assignments_driver_status`, `ix_shift_assignments_shift_driver` |
| `dispatch_requests` | `DispatchRequest` | `request_id` (PK), `title`, `route_description`, `vehicle_id`, `required_qualification`, `scheduled_start`, `scheduled_end`, `priority`, `status` (`OPEN`/`ASSIGNED`/`CANCELLED`/`COMPLETED`), `assigned_driver_id` (FK `SET NULL`), `idempotency_key` (UNIQUE nullable), `ix_dispatch_requests_status_start` |
| `dispatch_assignments` | `DispatchAssignment` | `dispatch_assignment_id` (PK), `request_id` (FK `CASCADE`), `driver_id` (FK `CASCADE`), `decision_type` (`CONFIRMED`/`OVERRIDDEN`/`CANCELLED`), `status`, `recommended_rank`, `recommendation_score`, `was_top_recommendation`, `override_reason`, `safety_review_acknowledged`, `explanation_summary`, `factor_breakdown` (JSON), `decided_by`, `decided_at`, `idempotency_key` (UNIQUE nullable) |

---

## 3. Service & Transaction Architecture

- **`ShiftService` ([shift_service.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/services/shift_service.py)):**
  - Enforces break boundaries inside `[start_time, end_time]` and prevents overlapping break windows.
  - Enforces shift duration limits (`max_shift_duration_minutes`, prototype default `720`).
  - Uses `_acquire_write_lock(db)` (`BEGIN IMMEDIATE` on SQLite) when creating/updating shifts, assigning drivers, and checking in/out to eliminate double-booking races.
  - Detects missed check-ins dynamically whenever `now > start_time + check_in_grace_minutes` while `assignment_status == "ASSIGNED"`.
- **`DriverAvailabilityService` ([availability_service.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/services/availability_service.py)):**
  - Computes rest intervals since last completed shift against `target_start_time` while evaluating monitoring freshness against `reference_time` (`utc_now()`).
- **`DispatchService` ([dispatch_service.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/services/dispatch_service.py)):**
  - Idempotent request creation & confirmation (`idempotency_key`).
  - Serializes `confirm_assignment()` under `_acquire_write_lock(db)` to prevent concurrent confirmations on the same request or overlapping requests for the same driver (`409 Conflict`).

---

## 4. API & WebSocket Surface

### REST Endpoints
- **Shifts ([shifts.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/api/shifts.py)):** `GET/POST /api/shifts`, `GET/PATCH /api/shifts/{shift_id}`, `POST /api/shifts/{shift_id}/assignments`, `DELETE /api/shifts/{shift_id}/assignments/{driver_id}`, `POST /api/shifts/{shift_id}/check-in`, `POST /api/shifts/{shift_id}/check-out`, `GET /api/shifts/analytics/summary`, `GET /api/shifts/drivers/{driver_id}/history`.
- **Availability ([availability.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/api/availability.py)):** `GET /api/availability`, `GET /api/availability/{driver_id}`, `PATCH /api/availability/{driver_id}/profile`.
- **Dispatch ([dispatch.py](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/api/dispatch.py)):** `GET /api/dispatch/policy`, `GET /api/dispatch/analytics/summary`, `GET /api/dispatch/history`, `GET/POST /api/dispatch/requests`, `GET /api/dispatch/requests/{request_id}`, `GET /api/dispatch/requests/{request_id}/recommendations`, `POST /api/dispatch/requests/{request_id}/confirm`, `POST /api/dispatch/requests/{request_id}/complete`.

### `/ws/fleet` WebSocket Event Types
All emitted inside canonical `{ "event_type": ..., "timestamp": ..., "data": ... }` envelopes and handled with ID/`updated_at` deduplication in [websocket.ts](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/types/websocket.ts) and [realtimeReducers.ts](file:///Users/ishaananandwad/Desktop/DRIVEALERT/frontend/src/utils/realtimeReducers.ts):
- `shift_created`, `shift_updated`, `shift_started`, `shift_completed`
- `driver_checked_in`, `driver_checked_out`, `driver_assignment_changed`
- `dispatch_request_created`, `dispatch_recommendation_generated`, `dispatch_assignment_confirmed`, `dispatch_assignment_overridden`
