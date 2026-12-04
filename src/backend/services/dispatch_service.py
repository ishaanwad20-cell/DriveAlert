"""Rule-based explainable driver dispatch recommendation & confirmation service."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.backend.config import DispatchPolicyConfig, load_dispatch_policy_config
from src.backend.models import (
    Alert,
    DispatchAssignment,
    DispatchRequest,
    Driver,
    Shift,
    ShiftAssignment,
    ensure_utc,
    utc_now,
)
from src.backend.schemas import (
    AcknowledgementStatus,
    AlertLevel,
    ConnectionStatus,
    DispatchAnalyticsSummary,
    DispatchAssignmentResponse,
    DispatchCandidateRecommendation,
    DispatchConfirmRequest,
    DispatchDecisionType,
    DispatchFactorScore,
    DispatchPolicyResponse,
    DispatchRecommendationResponse,
    DispatchRequestCreate,
    DispatchRequestResponse,
    DispatchRequestStatus,
    EmploymentStatus,
    ShiftAssignmentStatus,
    ShiftStatus,
)
from src.backend.services.availability_service import DriverAvailabilityService
from src.backend.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from src.backend.services.shift_service import (
    ACTIVE_ASSIGNMENT_STATES,
    ACTIVE_SHIFT_STATES,
    _acquire_write_lock,
)
from src.backend.services.websocket_manager import FleetWebSocketManager


class DispatchService:
    """Transparent rule-based dispatch scoring, manager override, and history service."""

    def __init__(
        self,
        ws_manager: Optional[FleetWebSocketManager] = None,
        policy: Optional[DispatchPolicyConfig] = None,
        availability_service: Optional[DriverAvailabilityService] = None,
    ) -> None:
        self._ws_manager = ws_manager
        self._policy = policy or load_dispatch_policy_config()
        self._availability = availability_service or DriverAvailabilityService(
            policy=self._policy
        )

    def _broadcast(self, event_type: str, data: Dict[str, object]) -> None:
        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(event_type, data)

    def get_policy(self) -> DispatchPolicyResponse:
        w = self._policy.scoring_weights
        return DispatchPolicyResponse(
            policy_label=self._policy.policy_label,
            min_rest_between_shifts_minutes=self._policy.min_rest_between_shifts_minutes,
            max_shift_duration_minutes=self._policy.max_shift_duration_minutes,
            check_in_grace_minutes=self._policy.check_in_grace_minutes,
            block_on_insufficient_rest=self._policy.block_on_insufficient_rest,
            monitoring_freshness_window_sec=self._policy.monitoring_freshness_window_sec,
            device_disconnected_penalizes_only_readiness=self._policy.device_disconnected_penalizes_only_readiness,
            require_manager_safety_review_ack=self._policy.require_manager_safety_review_ack,
            scoring_weights={
                "shift_availability": w.shift_availability,
                "rest_compliance": w.rest_compliance,
                "workload_balance": w.workload_balance,
                "device_health": w.device_health,
                "assignment_history": w.assignment_history,
                "safety_review": w.safety_review,
            },
        )

    def create_request(
        self, db: Session, payload: DispatchRequestCreate
    ) -> DispatchRequestResponse:
        if payload.idempotency_key:
            existing = db.scalar(
                select(DispatchRequest).where(
                    DispatchRequest.idempotency_key == payload.idempotency_key
                )
            )
            if existing is not None:
                return DispatchRequestResponse.model_validate(existing)

        req_id = payload.request_id or f"dsp_{uuid.uuid4().hex[:10]}"
        if db.get(DispatchRequest, req_id) is not None:
            raise ConflictError(f"Dispatch request '{req_id}' already exists")

        now = utc_now()
        req = DispatchRequest(
            request_id=req_id,
            title=payload.title,
            route_description=payload.route_description,
            vehicle_id=payload.vehicle_id,
            required_qualification=(
                payload.required_qualification.strip().upper()
                if payload.required_qualification
                else None
            ),
            scheduled_start=ensure_utc(payload.scheduled_start),  # type: ignore[arg-type]
            scheduled_end=ensure_utc(payload.scheduled_end),  # type: ignore[arg-type]
            priority=payload.priority.value,
            status=DispatchRequestStatus.OPEN.value,
            created_by=payload.created_by,
            idempotency_key=payload.idempotency_key,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        db.add(req)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Dispatch request conflicts with existing record") from exc
        db.refresh(req)

        res = DispatchRequestResponse.model_validate(req)
        self._broadcast("dispatch_request_created", res.model_dump(mode="json"))
        return res

    def get_request(self, db: Session, request_id: str) -> DispatchRequest:
        req = db.get(DispatchRequest, request_id)
        if req is None:
            raise NotFoundError(f"Dispatch request '{request_id}' not found")
        return req

    def list_requests(
        self,
        db: Session,
        *,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[DispatchRequestResponse], int]:
        stmt = select(DispatchRequest)
        count_stmt = select(func.count()).select_from(DispatchRequest)
        if status is not None:
            stmt = stmt.where(DispatchRequest.status == status)
            count_stmt = count_stmt.where(DispatchRequest.status == status)
        if priority is not None:
            stmt = stmt.where(DispatchRequest.priority == priority)
            count_stmt = count_stmt.where(DispatchRequest.priority == priority)

        total = int(db.scalar(count_stmt) or 0)
        items = list(
            db.scalars(
                stmt.order_by(DispatchRequest.created_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        return [DispatchRequestResponse.model_validate(i) for i in items], total

    def _find_overlapping_active_dispatch(
        self,
        db: Session,
        driver_id: str,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_request_id: Optional[str] = None,
    ) -> Optional[DispatchRequest]:
        rows = list(
            db.scalars(
                select(DispatchRequest)
                .join(
                    DispatchAssignment,
                    DispatchAssignment.request_id == DispatchRequest.request_id,
                )
                .where(
                    DispatchAssignment.driver_id == driver_id,
                    DispatchAssignment.status == "ACTIVE",
                    DispatchRequest.status == DispatchRequestStatus.ASSIGNED.value,
                )
            )
        )
        s0 = ensure_utc(start_time)
        e0 = ensure_utc(end_time)
        assert s0 is not None and e0 is not None
        for other in rows:
            if exclude_request_id and other.request_id == exclude_request_id:
                continue
            o0 = ensure_utc(other.scheduled_start)
            o1 = ensure_utc(other.scheduled_end)
            if o0 is not None and o1 is not None and s0 < o1 and o0 < e0:
                return other
        return None

    def _score_candidate(
        self,
        db: Session,
        driver: Driver,
        req: DispatchRequest,
        ref_now: datetime,
    ) -> DispatchCandidateRecommendation:
        req_start = ensure_utc(req.scheduled_start)
        req_end = ensure_utc(req.scheduled_end)
        assert req_start is not None and req_end is not None

        avail = self._availability.evaluate_driver(
            db, driver, reference_time=ref_now, target_start_time=req_start
        )

        exclusion_reasons: List[str] = []
        attention_flags: List[str] = []

        if avail.employment_status != EmploymentStatus.ACTIVE.value:
            exclusion_reasons.append(
                f"Employment status is {avail.employment_status}"
            )

        if (
            req.required_qualification
            and req.required_qualification.upper()
            not in {q.upper() for q in avail.qualifications}
        ):
            exclusion_reasons.append(
                f"Missing required qualification '{req.required_qualification}'"
            )

        overlap_dispatch = self._find_overlapping_active_dispatch(
            db, driver.driver_id, req_start, req_end, exclude_request_id=req.request_id
        )
        if overlap_dispatch is not None:
            exclusion_reasons.append(
                f"Already assigned to overlapping dispatch '{overlap_dispatch.title}' ({overlap_dispatch.request_id})"
            )

        immediate_start = req_start <= ref_now + timedelta(minutes=15)
        if immediate_start and avail.duty_status == ShiftStatus.DRIVING.value:
            exclusion_reasons.append("Currently DRIVING on an active route")

        if avail.on_scheduled_break and immediate_start:
            exclusion_reasons.append("Currently within a scheduled rest break")

        if (
            self._policy.block_on_insufficient_rest
            and not avail.rest_compliant
            and avail.rest_minutes_since_last_shift is not None
        ):
            exclusion_reasons.append(
                f"Rest interval {avail.rest_minutes_since_last_shift}m violates configured prototype policy minimum ({self._policy.min_rest_between_shifts_minutes}m)"
            )

        weights = self._policy.scoring_weights
        w_sum = max(1e-6, weights.total_weight())

        # Factor 1: Shift Availability
        covering_shifts = list(
            db.scalars(
                select(Shift)
                .join(ShiftAssignment, ShiftAssignment.shift_id == Shift.shift_id)
                .where(
                    ShiftAssignment.driver_id == driver.driver_id,
                    ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
                    Shift.status.in_(ACTIVE_SHIFT_STATES),
                    Shift.start_time <= req_start,
                    Shift.end_time >= req_end,
                )
            )
        )
        if covering_shifts and avail.duty_status == ShiftStatus.ON_DUTY.value:
            shift_raw = 1.0
            shift_note = f"Checked in / on duty inside shift '{covering_shifts[0].shift_name}'"
        elif covering_shifts:
            shift_raw = 0.85
            shift_note = f"Scheduled shift '{covering_shifts[0].shift_name}' covers request window"
        elif avail.duty_status == ShiftStatus.ON_DUTY.value:
            shift_raw = 0.75
            shift_note = "Currently ON_DUTY and unallocated for requested window"
        elif avail.duty_status == ShiftStatus.OFF_DUTY.value:
            shift_raw = 0.5
            shift_note = "Standby OFF_DUTY with no conflicting shift"
        else:
            shift_raw = 0.25
            shift_note = f"Limited availability ({avail.duty_status})"

        # Factor 2: Rest Interval Compliance
        if avail.rest_minutes_since_last_shift is None:
            rest_raw = 0.95
            rest_note = "No prior recorded shift constraining rest window"
        elif avail.rest_minutes_since_last_shift >= int(
            self._policy.min_rest_between_shifts_minutes * 1.25
        ):
            rest_raw = 1.0
            rest_note = f"{avail.rest_minutes_since_last_shift}m rest exceeds policy buffer"
        elif avail.rest_compliant:
            rest_raw = 0.8
            rest_note = (
                f"{avail.rest_minutes_since_last_shift}m rest meets {self._policy.min_rest_between_shifts_minutes}m policy"
            )
        else:
            ratio = (
                avail.rest_minutes_since_last_shift
                / max(1, self._policy.min_rest_between_shifts_minutes)
            )
            rest_raw = round(max(0.0, min(0.5, ratio * 0.5)), 2)
            rest_note = f"Rest deficit ({avail.rest_minutes_since_last_shift}m vs {self._policy.min_rest_between_shifts_minutes}m policy)"

        # Factor 3: Current Workload (24h completed/active dispatches + shift count)
        lookback = ref_now - timedelta(hours=24)
        recent_dispatches = int(
            db.scalar(
                select(func.count())
                .select_from(DispatchAssignment)
                .where(
                    DispatchAssignment.driver_id == driver.driver_id,
                    DispatchAssignment.decided_at >= lookback,
                    DispatchAssignment.decision_type != DispatchDecisionType.CANCELLED.value,
                )
            )
            or 0
        )
        workload_raw = round(max(0.2, 1.0 - 0.2 * recent_dispatches), 2)
        workload_note = f"{recent_dispatches} dispatch assignment(s) in past 24h"

        # Factor 4: Device Health & Monitoring Readiness (NEVER treats offline device as fatigue)
        if (
            avail.device_status == ConnectionStatus.CONNECTED.value
            and avail.monitoring_fresh
        ):
            dev_raw = 1.0
            dev_note = f"Device '{avail.assigned_device_id}' connected with fresh telemetry"
        elif avail.device_status == ConnectionStatus.CONNECTED.value:
            dev_raw = 0.75
            dev_note = f"Device '{avail.assigned_device_id}' connected; telemetry warming up/stale"
        elif avail.device_status == "CONNECTED_LEAD_OFF":
            dev_raw = 0.55
            dev_note = f"Device '{avail.assigned_device_id}' online but ECG lead-off active"
            attention_flags.append("Device ECG lead-off active — verify sensor fit")
        elif avail.assigned_device_id:
            dev_raw = 0.35
            dev_note = f"Device '{avail.assigned_device_id}' {avail.device_status} (reduces monitoring readiness only, not fatigue)"
            attention_flags.append(
                f"Assigned monitoring device {avail.device_status} (does not imply fatigue)"
            )
        else:
            dev_raw = 0.3
            dev_note = "No monitoring device assigned (telemetry coverage unavailable)"
            attention_flags.append("No assigned monitoring device")

        # Factor 5: Assignment & Attendance Reliability History
        shift_asgns = list(
            db.scalars(
                select(ShiftAssignment).where(
                    ShiftAssignment.driver_id == driver.driver_id,
                    ShiftAssignment.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value,
                )
            )
        )
        if not shift_asgns:
            hist_raw = 0.7
            hist_note = "No prior shift attendance history (neutral baseline)"
        else:
            attended = sum(
                1
                for a in shift_asgns
                if a.assignment_status
                in {
                    ShiftAssignmentStatus.CHECKED_IN.value,
                    ShiftAssignmentStatus.CHECKED_OUT.value,
                }
            )
            hist_raw = round(0.4 + 0.6 * (attended / len(shift_asgns)), 2)
            hist_note = f"Attended {attended}/{len(shift_asgns)} scheduled shift assignment(s)"

        # Factor 6: Safety Review Status (flagged for manager attention, NEVER auto-rejects)
        if avail.unresolved_high_priority_alerts > 0:
            safety_raw = 0.15
            safety_note = f"{avail.unresolved_high_priority_alerts} unresolved HIGH_PRIORITY alert(s) pending manager review"
            attention_flags.append(
                f"Requires manager safety review: {avail.unresolved_high_priority_alerts} unresolved HIGH_PRIORITY alert(s)"
            )
        elif avail.unresolved_alert_count > 0:
            safety_raw = 0.45
            safety_note = f"{avail.unresolved_alert_count} unresolved non-critical alert(s) open"
            if avail.requires_safety_review:
                attention_flags.append(
                    f"Requires manager safety review: {avail.unresolved_alert_count} unresolved alert(s)"
                )
        else:
            safety_raw = 1.0
            safety_note = "Zero unresolved fatigue/system safety review alerts"

        raw_factors = [
            ("shift_availability", weights.shift_availability, shift_raw, shift_note),
            ("rest_compliance", weights.rest_compliance, rest_raw, rest_note),
            ("workload_balance", weights.workload_balance, workload_raw, workload_note),
            ("device_health", weights.device_health, dev_raw, dev_note),
            ("assignment_history", weights.assignment_history, hist_raw, hist_note),
            ("safety_review", weights.safety_review, safety_raw, safety_note),
        ]

        factor_scores: List[DispatchFactorScore] = []
        total_score = 0.0
        for name, weight, raw_val, rationale in raw_factors:
            normalized_w = (weight / w_sum) * 100.0
            pts = round(normalized_w * raw_val, 2)
            total_score += pts
            factor_scores.append(
                DispatchFactorScore(
                    factor_name=name,
                    weight=round(normalized_w, 2),
                    raw_score_0_to_1=round(raw_val, 3),
                    weighted_points=pts,
                    rationale=rationale,
                )
            )

        total_score = round(total_score, 2)
        eligible = len(exclusion_reasons) == 0

        if not eligible:
            summary = f"Excluded: {'; '.join(exclusion_reasons)}"
        elif attention_flags:
            summary = f"Eligible (score {total_score:.1f}/100) — Review notes: {'; '.join(attention_flags)}"
        else:
            summary = f"Eligible (score {total_score:.1f}/100) — {shift_note}; {rest_note}"

        return DispatchCandidateRecommendation(
            driver_id=driver.driver_id,
            full_name=driver.full_name,
            employee_code=driver.employee_code,
            eligible=eligible,
            rank=None,
            total_score=total_score,
            recommended=False,
            requires_safety_review=avail.requires_safety_review,
            exclusion_reasons=exclusion_reasons,
            attention_flags=attention_flags,
            explanation_summary=summary,
            factor_scores=factor_scores,
            availability=avail,
        )

    def generate_recommendations(
        self,
        db: Session,
        request_id: str,
        *,
        broadcast: bool = True,
        reference_time: Optional[datetime] = None,
    ) -> DispatchRecommendationResponse:
        req = self.get_request(db, request_id)
        ref_now = ensure_utc(reference_time) or utc_now()
        drivers = list(db.scalars(select(Driver).order_by(Driver.driver_id.asc())))

        evaluated = [self._score_candidate(db, d, req, ref_now) for d in drivers]
        eligible = [c for c in evaluated if c.eligible]
        excluded = [c for c in evaluated if not c.eligible]

        eligible.sort(key=lambda c: (-c.total_score, c.driver_id))
        excluded.sort(key=lambda c: (-c.total_score, c.driver_id))

        for idx, cand in enumerate(eligible, start=1):
            cand.rank = idx
            cand.recommended = idx == 1

        ranked = eligible + excluded
        res = DispatchRecommendationResponse(
            request=DispatchRequestResponse.model_validate(req),
            policy=self.get_policy(),
            generated_at=ref_now,
            eligible_count=len(eligible),
            excluded_count=len(excluded),
            candidates=ranked,
        )
        if broadcast:
            self._broadcast(
                "dispatch_recommendation_generated",
                {
                    "request_id": req.request_id,
                    "eligible_count": res.eligible_count,
                    "excluded_count": res.excluded_count,
                    "top_driver_id": eligible[0].driver_id if eligible else None,
                    "generated_at": ref_now.isoformat(),
                },
            )
        return res

    def confirm_assignment(
        self, db: Session, request_id: str, payload: DispatchConfirmRequest
    ) -> DispatchAssignmentResponse:
        """Atomically confirm a recommended driver or record a manager override."""
        if payload.idempotency_key:
            existing_asgn = db.scalar(
                select(DispatchAssignment).where(
                    DispatchAssignment.idempotency_key == payload.idempotency_key
                )
            )
            if existing_asgn is not None:
                req_obj = db.get(DispatchRequest, existing_asgn.request_id)
                drv_obj = db.get(Driver, existing_asgn.driver_id)
                return DispatchAssignmentResponse(
                    dispatch_assignment_id=existing_asgn.dispatch_assignment_id,
                    request_id=existing_asgn.request_id,
                    driver_id=existing_asgn.driver_id,
                    driver_name=drv_obj.full_name if drv_obj else None,
                    request_title=req_obj.title if req_obj else None,
                    decision_type=existing_asgn.decision_type,
                    status=existing_asgn.status,
                    recommended_rank=existing_asgn.recommended_rank,
                    recommendation_score=existing_asgn.recommendation_score,
                    was_top_recommendation=existing_asgn.was_top_recommendation,
                    override_reason=existing_asgn.override_reason,
                    safety_review_acknowledged=existing_asgn.safety_review_acknowledged,
                    explanation_summary=existing_asgn.explanation_summary,
                    factor_breakdown=existing_asgn.factor_breakdown,
                    decided_by=existing_asgn.decided_by,
                    decided_at=existing_asgn.decided_at,
                    created_at=existing_asgn.created_at,
                )

        _acquire_write_lock(db)

        req = self.get_request(db, request_id)
        if req.status != DispatchRequestStatus.OPEN.value:
            raise ConflictError(
                f"Dispatch request '{request_id}' is already '{req.status}'"
            )

        driver = db.get(Driver, payload.driver_id)
        if driver is None:
            raise NotFoundError(f"Driver '{payload.driver_id}' not found")

        overlap = self._find_overlapping_active_dispatch(
            db,
            payload.driver_id,
            req.scheduled_start,
            req.scheduled_end,
            exclude_request_id=request_id,
        )
        if overlap is not None:
            raise ConflictError(
                f"Driver '{payload.driver_id}' is concurrently assigned to overlapping dispatch '{overlap.request_id}'"
            )

        recs = self.generate_recommendations(db, request_id, broadcast=False)
        cand = next(
            (c for c in recs.candidates if c.driver_id == payload.driver_id), None
        )
        if cand is None:  # pragma: no cover
            raise NotFoundError(f"Candidate '{payload.driver_id}' not evaluated")

        if (
            cand.requires_safety_review
            and self._policy.require_manager_safety_review_ack
            and not payload.safety_review_acknowledged
        ):
            raise ValidationError(
                "Driver has pending safety review alert(s); set safety_review_acknowledged=true after manager review"
            )

        is_top = bool(cand.eligible and cand.rank == 1)
        clean_reason = (payload.override_reason or "").strip()

        if not cand.eligible and not payload.override:
            raise ConflictError(
                f"Driver '{payload.driver_id}' is excluded ({'; '.join(cand.exclusion_reasons)}); explicit override with reason required"
            )

        if payload.override or not is_top:
            if not clean_reason:
                raise ValidationError(
                    "override_reason is required when assigning outside the top eligible recommendation"
                )
            decision_type = DispatchDecisionType.OVERRIDDEN.value
        else:
            decision_type = DispatchDecisionType.CONFIRMED.value

        now = utc_now()
        asgn = DispatchAssignment(
            dispatch_assignment_id=f"das_{uuid.uuid4().hex[:10]}",
            request_id=request_id,
            driver_id=payload.driver_id,
            decision_type=decision_type,
            status="ACTIVE",
            recommended_rank=cand.rank,
            recommendation_score=cand.total_score,
            was_top_recommendation=is_top,
            override_reason=clean_reason if clean_reason else None,
            safety_review_acknowledged=payload.safety_review_acknowledged,
            explanation_summary=cand.explanation_summary,
            factor_breakdown={
                "factors": [f.model_dump(mode="json") for f in cand.factor_scores],
                "exclusion_reasons": cand.exclusion_reasons,
                "attention_flags": cand.attention_flags,
            },
            decided_by=payload.actor_id,
            decided_at=now,
            idempotency_key=payload.idempotency_key,
            created_at=now,
        )
        db.add(asgn)
        req.status = DispatchRequestStatus.ASSIGNED.value
        req.assigned_driver_id = payload.driver_id
        req.assigned_at = now
        req.updated_at = now

        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Concurrent dispatch confirmation conflict") from exc

        db.refresh(asgn)
        res = DispatchAssignmentResponse(
            dispatch_assignment_id=asgn.dispatch_assignment_id,
            request_id=asgn.request_id,
            driver_id=asgn.driver_id,
            driver_name=driver.full_name,
            request_title=req.title,
            decision_type=asgn.decision_type,
            status=asgn.status,
            recommended_rank=asgn.recommended_rank,
            recommendation_score=asgn.recommendation_score,
            was_top_recommendation=asgn.was_top_recommendation,
            override_reason=asgn.override_reason,
            safety_review_acknowledged=asgn.safety_review_acknowledged,
            explanation_summary=asgn.explanation_summary,
            factor_breakdown=asgn.factor_breakdown,
            decided_by=asgn.decided_by,
            decided_at=asgn.decided_at,
            created_at=asgn.created_at,
        )
        ev_type = (
            "dispatch_assignment_overridden"
            if decision_type == DispatchDecisionType.OVERRIDDEN.value
            else "dispatch_assignment_confirmed"
        )
        self._broadcast(ev_type, res.model_dump(mode="json"))
        return res

    def complete_request(self, db: Session, request_id: str) -> DispatchRequestResponse:
        _acquire_write_lock(db)
        req = self.get_request(db, request_id)
        if req.status != DispatchRequestStatus.ASSIGNED.value:
            raise ConflictError(
                f"Dispatch request '{request_id}' must be ASSIGNED before completion"
            )
        req.status = DispatchRequestStatus.COMPLETED.value
        req.updated_at = utc_now()
        for asgn in db.scalars(
            select(DispatchAssignment).where(
                DispatchAssignment.request_id == request_id,
                DispatchAssignment.status == "ACTIVE",
            )
        ):
            asgn.status = "COMPLETED"
        db.commit()
        db.refresh(req)
        return DispatchRequestResponse.model_validate(req)

    def list_history(
        self,
        db: Session,
        *,
        driver_id: Optional[str] = None,
        request_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[DispatchAssignmentResponse], int]:
        stmt = select(DispatchAssignment)
        count_stmt = select(func.count()).select_from(DispatchAssignment)
        if driver_id is not None:
            stmt = stmt.where(DispatchAssignment.driver_id == driver_id)
            count_stmt = count_stmt.where(DispatchAssignment.driver_id == driver_id)
        if request_id is not None:
            stmt = stmt.where(DispatchAssignment.request_id == request_id)
            count_stmt = count_stmt.where(DispatchAssignment.request_id == request_id)

        total = int(db.scalar(count_stmt) or 0)
        rows = list(
            db.scalars(
                stmt.order_by(DispatchAssignment.decided_at.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        drivers = {d.driver_id: d.full_name for d in db.scalars(select(Driver))}
        requests = {
            r.request_id: r.title for r in db.scalars(select(DispatchRequest))
        }
        items = [
            DispatchAssignmentResponse(
                dispatch_assignment_id=r.dispatch_assignment_id,
                request_id=r.request_id,
                driver_id=r.driver_id,
                driver_name=drivers.get(r.driver_id),
                request_title=requests.get(r.request_id),
                decision_type=r.decision_type,
                status=r.status,
                recommended_rank=r.recommended_rank,
                recommendation_score=r.recommendation_score,
                was_top_recommendation=r.was_top_recommendation,
                override_reason=r.override_reason,
                safety_review_acknowledged=r.safety_review_acknowledged,
                explanation_summary=r.explanation_summary,
                factor_breakdown=r.factor_breakdown,
                decided_by=r.decided_by,
                decided_at=r.decided_at,
                created_at=r.created_at,
            )
            for r in rows
        ]
        return items, total

    def get_analytics_summary(self, db: Session) -> DispatchAnalyticsSummary:
        open_reqs = int(
            db.scalar(
                select(func.count())
                .select_from(DispatchRequest)
                .where(DispatchRequest.status == DispatchRequestStatus.OPEN.value)
            )
            or 0
        )
        assigned_reqs = int(
            db.scalar(
                select(func.count())
                .select_from(DispatchRequest)
                .where(DispatchRequest.status == DispatchRequestStatus.ASSIGNED.value)
            )
            or 0
        )
        completed_reqs = int(
            db.scalar(
                select(func.count())
                .select_from(DispatchRequest)
                .where(DispatchRequest.status == DispatchRequestStatus.COMPLETED.value)
            )
            or 0
        )
        total_conf = int(
            db.scalar(select(func.count()).select_from(DispatchAssignment)) or 0
        )
        overrides = int(
            db.scalar(
                select(func.count())
                .select_from(DispatchAssignment)
                .where(
                    DispatchAssignment.decision_type
                    == DispatchDecisionType.OVERRIDDEN.value
                )
            )
            or 0
        )
        override_rate = (
            round(100.0 * overrides / total_conf, 1) if total_conf > 0 else 0.0
        )

        avail_list = self._availability.list_availability(db)
        avail_drivers = sum(1 for a in avail_list if a.available_for_dispatch)
        pending_safety = sum(1 for a in avail_list if a.requires_safety_review)

        return DispatchAnalyticsSummary(
            open_requests_count=open_reqs,
            assigned_requests_count=assigned_reqs,
            completed_requests_count=completed_reqs,
            total_confirmations=total_conf,
            override_count=overrides,
            override_rate_pct=override_rate,
            available_drivers_count=avail_drivers,
            pending_safety_reviews_count=pending_safety,
            timestamp=utc_now(),
        )
