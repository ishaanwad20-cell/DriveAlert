# DriveAlert — Module 11 Explainable Dispatch Logic & Prototype Policy

> [!NOTE]
> All policy thresholds and rule weights configured in [dispatch_policy.yaml](file:///Users/ishaananandwad/Desktop/DRIVEALERT/configs/dispatch_policy.yaml) are **PROTOTYPE OPERATIONAL POLICY SETTINGS (NOT LEGAL HOS REGULATIONS)**. Replace thresholds with organization-specific and jurisdiction-specific rules before production deployment.

---

## 1. Hard Eligibility Filters (Exclusion Rules)

Before scoring a candidate for a `DispatchRequest` over `[scheduled_start, scheduled_end)`, [DispatchService._score_candidate](file:///Users/ishaananandwad/Desktop/DRIVEALERT/src/backend/services/dispatch_service.py) checks operational blockers and produces explicit human-readable `exclusion_reasons`:

1. **Operational Employment Inactive:** `employment_status != "ACTIVE"` (`ON_LEAVE`, `SUSPENDED`, `INACTIVE`).
2. **Missing Qualification:** `request.required_qualification` is set and absent from the driver's `qualifications_json`.
3. **Overlapping Confirmed Dispatch:** Driver already holds an `ACTIVE` `DispatchAssignment` whose `DispatchRequest` interval overlaps `[scheduled_start, scheduled_end)`.
4. **Immediate Active Driving / Scheduled Break Conflict:** Request starts within 15 minutes (`immediate_start`) while driver is currently `DRIVING` or within an active break window.
5. **Configurable Rest Interval Policy:** `policy.block_on_insufficient_rest == true` and `rest_minutes_since_last_shift < min_rest_between_shifts_minutes` (default `480` min / 8h).

### Explicit Safety & Telemetry Non-Exclusion Guardrails
- **Disconnected Device:** A `DISCONNECTED` or missing monitoring device **never** marks a driver fatigued or excluded; it lowers only the `device_health` readiness subscore and attaches an informational attention note.
- **Model-Generated `Alert` / Fatigue Event:** An unacknowledged or unresolved `HIGH_PRIORITY` / `WARNING` alert **never** independently declares a driver medically/legally unfit or automatically rejects the driver. Instead, it sets `requires_safety_review = true`, attaches explicit `attention_flags`, lowers `safety_review` points, and enforces `safety_review_acknowledged = true` confirmation by the manager.

---

## 2. Rule-Based Scoring Breakdown (`0–100` Points)

Scores are computed transparently using weights normalized from `configs/dispatch_policy.yaml`:

| Factor Key | Default Weight | Raw Score (`0.0–1.0`) Logic |
|---|---|---|
| `shift_availability` | `25.0` | `1.0` if checked-in / `ON_DUTY` within covering shift; `0.85` if scheduled covering shift; `0.75` if unallocated `ON_DUTY`; `0.50` standby `OFF_DUTY`; `0.25` constrained (`BREAK`/`DRIVING`) |
| `rest_compliance` | `20.0` | `0.95` if no prior shift constraint; `1.0` if rest `>= 1.25 * min_rest`; `0.80` if `>= min_rest`; `0.0–0.50` proportional if deficit and non-blocking policy |
| `workload_balance` | `15.0` | `max(0.20, 1.0 - 0.20 * dispatches_in_past_24h)` |
| `device_health` | `15.0` | `1.0` connected + fresh telemetry (`<= 300s`); `0.75` connected warming/stale; `0.55` connected with ECG lead-off; `0.35` device disconnected *(readiness only)*; `0.30` no assigned device |
| `assignment_history` | `15.0` | `0.70` neutral baseline with no history; `0.40 + 0.60 * (attended_shifts / total_assigned_shifts)` otherwise |
| `safety_review` | `10.0` | `1.0` if zero unresolved alerts; `0.45` if unresolved `INFO`/`WARNING` alert(s); `0.15` if unresolved `HIGH_PRIORITY` alert(s) |

$$
\text{Total Score} = \sum_{i} \left(\frac{w_i}{\sum_j w_j} \times 100\right) \times \text{raw\_score}_i
$$

---

## 3. Ranking, Confirmation & Manager Overrides

1. Eligible candidates are sorted by descending `total_score` (tie-breaker: ascending `driver_id`) and assigned `rank = 1, 2, ...`. Rank `1` receives `recommended = true`.
2. **Confirming Rank 1 Eligible Driver:** Records `decision_type = "CONFIRMED"` (`was_top_recommendation = true`). If `requires_safety_review == true` and `require_manager_safety_review_ack == true`, manager must explicitly submit `safety_review_acknowledged = true`.
3. **Manager Override (Non-Top or Excluded Driver):** Requires explicit `override = true` AND non-empty `override_reason`, persisting `decision_type = "OVERRIDDEN"` (`was_top_recommendation = false`) alongside full factor breakdown snapshot into `dispatch_assignments`.
4. **Concurrency Safety:** `DispatchService.confirm_assignment` runs inside a write lock (`_acquire_write_lock`), rejecting concurrent confirmations on the same request or overlapping requests for the same driver with `409 Conflict`.
