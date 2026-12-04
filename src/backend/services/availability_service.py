"""Transparent 6-layer driver availability engine for Module 11."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.backend.config import DispatchPolicyConfig, load_dispatch_policy_config
from src.backend.models import (
    Alert,
    Device,
    Driver,
    DriverOperationalProfile,
    MonitoringEvent,
    MonitoringSession,
    Shift,
    ShiftAssignment,
    ensure_utc,
    utc_now,
)
from src.backend.schemas import (
    AcknowledgementStatus,
    AlertLevel,
    ConnectionStatus,
    DriverAvailabilityResponse,
    DriverOperationalProfileUpdate,
    EmploymentStatus,
    ScheduledShiftStatus,
    SessionStatus,
    ShiftAssignmentStatus,
    ShiftStatus,
)
from src.backend.services.exceptions import NotFoundError
from src.backend.services.shift_service import ACTIVE_ASSIGNMENT_STATES, ACTIVE_SHIFT_STATES


class DriverAvailabilityService:
    """Evaluates driver readiness keeping operational, device, monitoring, and safety separate."""

    def __init__(self, policy: Optional[DispatchPolicyConfig] = None) -> None:
        self._policy = policy or load_dispatch_policy_config()

    @property
    def policy(self) -> DispatchPolicyConfig:
        return self._policy

    def update_operational_profile(
        self, db: Session, driver_id: str, payload: DriverOperationalProfileUpdate
    ) -> DriverOperationalProfile:
        driver = db.get(Driver, driver_id)
        if driver is None:
            raise NotFoundError(f"Driver '{driver_id}' not found")

        profile = db.get(DriverOperationalProfile, driver_id)
        if profile is None:
            profile = DriverOperationalProfile(
                driver_id=driver_id,
                employment_status=EmploymentStatus.ACTIVE.value,
                qualifications_json=["STANDARD"],
            )
            db.add(profile)

        if payload.employment_status is not None:
            profile.employment_status = payload.employment_status.value
        if payload.qualifications is not None:
            cleaned = [
                q.strip().upper()
                for q in payload.qualifications
                if isinstance(q, str) and q.strip()
            ]
            profile.qualifications_json = list(dict.fromkeys(cleaned)) or ["STANDARD"]
        if payload.home_base is not None:
            profile.home_base = payload.home_base
        if payload.notes is not None:
            profile.notes = payload.notes
        profile.updated_at = utc_now()

        db.commit()
        db.refresh(profile)
        return profile

    def evaluate_driver(
        self,
        db: Session,
        driver: Driver,
        *,
        reference_time: Optional[datetime] = None,
        target_start_time: Optional[datetime] = None,
    ) -> DriverAvailabilityResponse:
        ref_now = ensure_utc(reference_time) or utc_now()
        rest_eval_time = ensure_utc(target_start_time) or ref_now
        notes: List[str] = []

        # 1. Operational Employment Status & Qualifications
        profile = db.get(DriverOperationalProfile, driver.driver_id)
        employment_status = (
            profile.employment_status if profile is not None else EmploymentStatus.ACTIVE.value
        )
        qualifications = (
            list(profile.qualifications_json)
            if profile is not None and profile.qualifications_json
            else ["STANDARD"]
        )
        if employment_status != EmploymentStatus.ACTIVE.value:
            notes.append(f"Employment status is {employment_status}")

        # 2. Duty Status (existing Driver.shift_status)
        duty_status = driver.shift_status

        # 3. Shift Status, Active Break, and Last Recorded Rest Interval
        shift_rows = list(
            db.execute(
                select(ShiftAssignment, Shift)
                .join(Shift, Shift.shift_id == ShiftAssignment.shift_id)
                .where(
                    ShiftAssignment.driver_id == driver.driver_id,
                    ShiftAssignment.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value,
                )
                .order_by(Shift.end_time.desc())
            )
        )

        active_shift: Optional[Shift] = None
        active_assignment: Optional[ShiftAssignment] = None
        on_break = duty_status == ShiftStatus.BREAK.value
        shift_status_detail = "NO_ACTIVE_SHIFT"
        last_ended_at: Optional[datetime] = None

        for asgn, shift in shift_rows:
            s_start = ensure_utc(shift.start_time)
            s_end = ensure_utc(shift.end_time)
            assert s_start is not None and s_end is not None

            if (
                shift.status in ACTIVE_SHIFT_STATES
                and asgn.assignment_status in ACTIVE_ASSIGNMENT_STATES
                and s_start <= ref_now <= s_end
            ):
                active_shift = shift
                active_assignment = asgn
                for brk in shift.break_schedule or []:
                    bs = ensure_utc(datetime.fromisoformat(str(brk["start_time"])))
                    be = ensure_utc(datetime.fromisoformat(str(brk["end_time"])))
                    if bs is not None and be is not None and bs <= ref_now <= be:
                        on_break = True
                        break
                if on_break:
                    shift_status_detail = "CHECKED_IN_ON_BREAK"
                elif asgn.assignment_status == ShiftAssignmentStatus.CHECKED_IN.value:
                    shift_status_detail = "CHECKED_IN_ACTIVE"
                else:
                    shift_status_detail = "ASSIGNED_AWAITING_CHECKIN"
                break

        if active_shift is None:
            for asgn, shift in shift_rows:
                s_start = ensure_utc(shift.start_time)
                assert s_start is not None
                if (
                    shift.status == ScheduledShiftStatus.SCHEDULED.value
                    and asgn.assignment_status in ACTIVE_ASSIGNMENT_STATES
                    and s_start > ref_now
                ):
                    shift_status_detail = "SCHEDULED_UPCOMING"
                    break

        for asgn, shift in shift_rows:
            candidate_end: Optional[datetime] = None
            if asgn.checked_out_at is not None:
                candidate_end = ensure_utc(asgn.checked_out_at)
            elif (
                shift.status == ScheduledShiftStatus.COMPLETED.value
                or ensure_utc(shift.end_time) <= rest_eval_time  # type: ignore[operator]
            ):
                if shift.status != ScheduledShiftStatus.CANCELLED.value:
                    candidate_end = ensure_utc(shift.end_time)
            if candidate_end is not None and candidate_end <= rest_eval_time:
                last_ended_at = candidate_end
                break

        rest_minutes: Optional[int] = None
        rest_compliant = True
        if last_ended_at is not None and active_assignment is None:
            rest_minutes = max(
                0, int((rest_eval_time - last_ended_at).total_seconds() // 60)
            )
            if rest_minutes < self._policy.min_rest_between_shifts_minutes:
                rest_compliant = False
                notes.append(
                    f"Rest interval {rest_minutes}m below prototype policy threshold ({self._policy.min_rest_between_shifts_minutes}m)"
                )

        if on_break:
            notes.append("Driver is currently within a scheduled break window")

        # 4. Device Status (kept strictly separate from fatigue/fitness)
        devices = list(
            db.scalars(
                select(Device)
                .where(Device.assigned_driver_id == driver.driver_id)
                .order_by(Device.updated_at.desc())
            )
        )
        primary_device = devices[0] if devices else None
        if primary_device is None:
            device_status = "NO_DEVICE_ASSIGNED"
            notes.append("No monitoring device assigned (monitoring coverage unavailable)")
        else:
            device_status = primary_device.connection_status
            if primary_device.connection_status != ConnectionStatus.CONNECTED.value:
                notes.append(
                    f"Device '{primary_device.device_id}' is {primary_device.connection_status} (affects monitoring readiness only, not fatigue)"
                )
            elif primary_device.lead_off_active:
                device_status = "CONNECTED_LEAD_OFF"
                notes.append(
                    f"Device '{primary_device.device_id}' reports ECG electrode lead-off"
                )

        # 5. Monitoring Status & Freshness
        active_session = db.scalar(
            select(MonitoringSession)
            .where(
                MonitoringSession.driver_id == driver.driver_id,
                MonitoringSession.status == SessionStatus.ACTIVE.value,
            )
            .order_by(MonitoringSession.started_at.desc())
        )
        latest_event = db.scalar(
            select(MonitoringEvent)
            .where(MonitoringEvent.driver_id == driver.driver_id)
            .order_by(MonitoringEvent.timestamp.desc())
        )
        latest_ts = ensure_utc(latest_event.timestamp) if latest_event else None
        monitoring_fresh = False
        if latest_ts is not None:
            age_sec = (ref_now - latest_ts).total_seconds()
            monitoring_fresh = (
                age_sec <= self._policy.monitoring_freshness_window_sec
            )

        if active_session is not None and monitoring_fresh:
            monitoring_status = "LIVE_FRESH"
        elif latest_ts is not None and not monitoring_fresh:
            monitoring_status = "STALE_TELEMETRY"
            notes.append(
                f"Latest monitoring telemetry is older than {self._policy.monitoring_freshness_window_sec}s"
            )
        elif active_session is not None:
            monitoring_status = "SESSION_WARMING_UP"
        else:
            monitoring_status = "NO_ACTIVE_MONITORING"

        # 6. Safety Review Status (ALERT never auto-declares driver unfit)
        unresolved_alerts = list(
            db.scalars(
                select(Alert).where(
                    Alert.driver_id == driver.driver_id,
                    Alert.acknowledgement_status != AcknowledgementStatus.RESOLVED.value,
                )
            )
        )
        unresolved_count = len(unresolved_alerts)
        high_priority_count = sum(
            1
            for a in unresolved_alerts
            if a.level == AlertLevel.HIGH_PRIORITY.value
        )
        warning_count = sum(
            1 for a in unresolved_alerts if a.level == AlertLevel.WARNING.value
        )
        requires_safety_review = high_priority_count > 0 or warning_count > 0
        if high_priority_count > 0:
            safety_review_status = "HIGH_PRIORITY_REVIEW_PENDING"
            notes.append(
                f"{high_priority_count} unresolved HIGH_PRIORITY alert(s) require manager review before dispatch"
            )
        elif warning_count > 0:
            safety_review_status = "WARNING_REVIEW_PENDING"
            notes.append(
                f"{warning_count} unresolved WARNING alert(s) flagged for manager review"
            )
        elif unresolved_count > 0:
            safety_review_status = "INFO_ALERT_OPEN"
        else:
            safety_review_status = "CLEAR"

        available_for_dispatch = (
            employment_status == EmploymentStatus.ACTIVE.value
            and duty_status != ShiftStatus.DRIVING.value
            and not on_break
            and (rest_compliant or not self._policy.block_on_insufficient_rest)
        )

        return DriverAvailabilityResponse(
            driver_id=driver.driver_id,
            full_name=driver.full_name,
            employee_code=driver.employee_code,
            employment_status=employment_status,
            duty_status=duty_status,
            shift_status_detail=shift_status_detail,
            device_status=device_status,
            monitoring_status=monitoring_status,
            safety_review_status=safety_review_status,
            available_for_dispatch=available_for_dispatch,
            requires_safety_review=requires_safety_review,
            assigned_device_id=primary_device.device_id if primary_device else None,
            active_session_id=active_session.session_id if active_session else None,
            active_shift_id=active_shift.shift_id if active_shift else None,
            active_shift_name=active_shift.shift_name if active_shift else None,
            on_scheduled_break=on_break,
            last_shift_ended_at=last_ended_at,
            rest_minutes_since_last_shift=rest_minutes,
            rest_compliant=rest_compliant,
            unresolved_alert_count=unresolved_count,
            unresolved_high_priority_alerts=high_priority_count,
            latest_monitoring_timestamp=latest_ts,
            monitoring_fresh=monitoring_fresh,
            qualifications=qualifications,
            notes=notes,
            policy_label=self._policy.policy_label,
        )

    def get_driver_availability(
        self,
        db: Session,
        driver_id: str,
        *,
        reference_time: Optional[datetime] = None,
    ) -> DriverAvailabilityResponse:
        driver = db.get(Driver, driver_id)
        if driver is None:
            raise NotFoundError(f"Driver '{driver_id}' not found")
        return self.evaluate_driver(db, driver, reference_time=reference_time)

    def list_availability(
        self,
        db: Session,
        *,
        available_only: bool = False,
        reference_time: Optional[datetime] = None,
    ) -> List[DriverAvailabilityResponse]:
        drivers = list(db.scalars(select(Driver).order_by(Driver.created_at.desc())))
        records = [
            self.evaluate_driver(db, d, reference_time=reference_time)
            for d in drivers
        ]
        if available_only:
            records = [r for r in records if r.available_for_dispatch]
        return records
