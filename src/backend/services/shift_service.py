"""Shift management, break validation, overlap prevention, and attendance service."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import uuid

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from src.backend.config import DispatchPolicyConfig, load_dispatch_policy_config
from src.backend.models import (
    Driver,
    Shift,
    ShiftAssignment,
    ensure_utc,
    utc_now,
)
from src.backend.schemas import (
    BreakWindowPayload,
    ScheduledShiftStatus,
    ShiftAnalyticsSummary,
    ShiftAssignDriverRequest,
    ShiftAssignmentResponse,
    ShiftAssignmentStatus,
    ShiftCheckActionRequest,
    ShiftCreate,
    ShiftResponse,
    ShiftStatus,
    ShiftUpdate,
)
from src.backend.services.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
)
from src.backend.services.websocket_manager import FleetWebSocketManager


ACTIVE_SHIFT_STATES = frozenset(
    {ScheduledShiftStatus.SCHEDULED.value, ScheduledShiftStatus.ACTIVE.value}
)
ACTIVE_ASSIGNMENT_STATES = frozenset(
    {
        ShiftAssignmentStatus.ASSIGNED.value,
        ShiftAssignmentStatus.CHECKED_IN.value,
    }
)


def _acquire_write_lock(db: Session) -> None:
    """Serialize write transactions on SQLite to prevent concurrent double-booking."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        if db.in_transaction():
            db.commit()
        db.execute(text("BEGIN IMMEDIATE"))


class ShiftService:
    """Service layer for shift scheduling, overlap prevention, breaks, and attendance."""

    def __init__(
        self,
        ws_manager: Optional[FleetWebSocketManager] = None,
        policy: Optional[DispatchPolicyConfig] = None,
    ) -> None:
        self._ws_manager = ws_manager
        self._policy = policy or load_dispatch_policy_config()

    @staticmethod
    def _intervals_overlap(
        start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime
    ) -> bool:
        a0 = ensure_utc(start_a)
        a1 = ensure_utc(end_a)
        b0 = ensure_utc(start_b)
        b1 = ensure_utc(end_b)
        assert a0 is not None and a1 is not None and b0 is not None and b1 is not None
        return a0 < b1 and b0 < a1

    @staticmethod
    def _serialize_breaks(breaks: List[BreakWindowPayload]) -> List[Dict[str, str]]:
        serialized: List[Dict[str, str]] = []
        for idx, brk in enumerate(sorted(breaks, key=lambda b: b.start_time)):
            serialized.append(
                {
                    "break_id": brk.break_id or f"brk_{idx + 1}_{uuid.uuid4().hex[:6]}",
                    "label": brk.label,
                    "start_time": ensure_utc(brk.start_time).isoformat(),  # type: ignore[union-attr]
                    "end_time": ensure_utc(brk.end_time).isoformat(),  # type: ignore[union-attr]
                }
            )
        return serialized

    def _validate_duration_and_breaks(
        self,
        start_time: datetime,
        end_time: datetime,
        breaks: Optional[List[BreakWindowPayload]] = None,
    ) -> None:
        s_utc = ensure_utc(start_time)
        e_utc = ensure_utc(end_time)
        assert s_utc is not None and e_utc is not None
        if e_utc <= s_utc:
            raise ValidationError("Shift end_time must be strictly after start_time")

        duration_min = (e_utc - s_utc).total_seconds() / 60.0
        max_min = float(self._policy.max_shift_duration_minutes)
        if duration_min > max_min:
            raise ValidationError(
                f"Shift duration ({int(duration_min)} min) exceeds policy limit ({int(max_min)} min)"
            )

        if breaks is not None:
            ordered = sorted(breaks, key=lambda b: b.start_time)
            for idx, brk in enumerate(ordered):
                bs = ensure_utc(brk.start_time)
                be = ensure_utc(brk.end_time)
                assert bs is not None and be is not None
                if bs < s_utc or be > e_utc:
                    raise ValidationError(
                        f"Break '{brk.label}' falls outside shift boundaries"
                    )
                if idx > 0:
                    prev_end = ensure_utc(ordered[idx - 1].end_time)
                    if prev_end is not None and bs < prev_end:
                        raise ValidationError(
                            f"Break '{brk.label}' overlaps an earlier scheduled break"
                        )

    def _check_driver_shift_overlap(
        self,
        db: Session,
        driver_id: str,
        start_time: datetime,
        end_time: datetime,
        *,
        exclude_shift_id: Optional[str] = None,
    ) -> Optional[Shift]:
        """Return any conflicting active/scheduled shift overlapping [start_time, end_time)."""
        rows = list(
            db.scalars(
                select(Shift)
                .join(ShiftAssignment, ShiftAssignment.shift_id == Shift.shift_id)
                .where(
                    ShiftAssignment.driver_id == driver_id,
                    ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
                    Shift.status.in_(ACTIVE_SHIFT_STATES),
                )
            )
        )
        for other in rows:
            if exclude_shift_id is not None and other.shift_id == exclude_shift_id:
                continue
            if self._intervals_overlap(
                start_time, end_time, other.start_time, other.end_time
            ):
                return other
        return None

    def _broadcast(self, event_type: str, data: Dict[str, object]) -> None:
        if self._ws_manager is not None:
            self._ws_manager.broadcast_from_sync(event_type, data)

    def _is_missed_checkin(
        self, shift: Shift, assignment: ShiftAssignment, now: datetime
    ) -> bool:
        if shift.status not in ACTIVE_SHIFT_STATES:
            return False
        if assignment.assignment_status != ShiftAssignmentStatus.ASSIGNED.value:
            return False
        if assignment.checked_in_at is not None:
            return False
        shift_start = ensure_utc(shift.start_time)
        assert shift_start is not None
        deadline = shift_start + timedelta(
            minutes=self._policy.check_in_grace_minutes
        )
        return now > deadline

    def serialize_shift(
        self,
        db: Session,
        shift: Shift,
        *,
        now: Optional[datetime] = None,
    ) -> ShiftResponse:
        ref_now = ensure_utc(now) or utc_now()
        assignments = list(
            db.scalars(
                select(ShiftAssignment)
                .where(ShiftAssignment.shift_id == shift.shift_id)
                .order_by(ShiftAssignment.assigned_at.asc())
            )
        )
        driver_ids = [a.driver_id for a in assignments]
        drivers_by_id: Dict[str, Driver] = {}
        if driver_ids:
            for drv in db.scalars(
                select(Driver).where(Driver.driver_id.in_(driver_ids))
            ):
                drivers_by_id[drv.driver_id] = drv

        serialized_assignments: List[ShiftAssignmentResponse] = []
        active_assigned = 0
        checked_in_count = 0
        missed_count = 0

        for asgn in assignments:
            drv = drivers_by_id.get(asgn.driver_id)
            missed = self._is_missed_checkin(shift, asgn, ref_now)
            if asgn.assignment_status in ACTIVE_ASSIGNMENT_STATES or (
                asgn.assignment_status == ShiftAssignmentStatus.CHECKED_OUT.value
            ):
                if asgn.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value:
                    active_assigned += 1
            if asgn.assignment_status in {
                ShiftAssignmentStatus.CHECKED_IN.value,
                ShiftAssignmentStatus.CHECKED_OUT.value,
            }:
                checked_in_count += 1
            if missed:
                missed_count += 1

            serialized_assignments.append(
                ShiftAssignmentResponse(
                    assignment_id=asgn.assignment_id,
                    shift_id=asgn.shift_id,
                    driver_id=asgn.driver_id,
                    driver_name=drv.full_name if drv else None,
                    employee_code=drv.employee_code if drv else None,
                    assignment_status=asgn.assignment_status,
                    assigned_at=asgn.assigned_at,
                    checked_in_at=asgn.checked_in_at,
                    checked_out_at=asgn.checked_out_at,
                    missed_check_in=missed,
                    assigned_by=asgn.assigned_by,
                    notes=asgn.notes,
                    created_at=asgn.created_at,
                    updated_at=asgn.updated_at,
                )
            )

        coverage = (
            min(100.0, round(100.0 * active_assigned / shift.required_drivers, 1))
            if shift.required_drivers > 0
            else 100.0
        )

        return ShiftResponse(
            shift_id=shift.shift_id,
            shift_name=shift.shift_name,
            start_time=shift.start_time,
            end_time=shift.end_time,
            status=shift.status,
            required_drivers=shift.required_drivers,
            assigned_count=active_assigned,
            checked_in_count=checked_in_count,
            missed_check_in_count=missed_count,
            coverage_pct=coverage,
            vehicle_id=shift.vehicle_id,
            required_qualification=shift.required_qualification,
            break_schedule=list(shift.break_schedule or []),
            notes=shift.notes,
            assignments=serialized_assignments,
            created_at=shift.created_at,
            updated_at=shift.updated_at,
        )

    def create_shift(self, db: Session, payload: ShiftCreate) -> ShiftResponse:
        """Create a new shift and optionally assign initial non-overlapping drivers."""
        self._validate_duration_and_breaks(
            payload.start_time, payload.end_time, payload.break_schedule
        )

        shift_id = payload.shift_id or f"shf_{uuid.uuid4().hex[:10]}"
        _acquire_write_lock(db)

        if db.get(Shift, shift_id) is not None:
            raise ConflictError(f"Shift '{shift_id}' already exists")

        now = utc_now()
        shift = Shift(
            shift_id=shift_id,
            shift_name=payload.shift_name,
            start_time=ensure_utc(payload.start_time),  # type: ignore[arg-type]
            end_time=ensure_utc(payload.end_time),  # type: ignore[arg-type]
            status=payload.status.value,
            required_drivers=payload.required_drivers,
            vehicle_id=payload.vehicle_id,
            required_qualification=payload.required_qualification,
            break_schedule=self._serialize_breaks(payload.break_schedule),
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        db.add(shift)

        unique_drivers = list(dict.fromkeys(payload.driver_ids))
        for driver_id in unique_drivers:
            drv = db.get(Driver, driver_id)
            if drv is None:
                db.rollback()
                raise NotFoundError(f"Driver '{driver_id}' not found")
            conflict = self._check_driver_shift_overlap(
                db, driver_id, shift.start_time, shift.end_time
            )
            if conflict is not None:
                db.rollback()
                raise ConflictError(
                    f"Driver '{driver_id}' has overlapping shift '{conflict.shift_id}' ({conflict.shift_name})"
                )
            db.add(
                ShiftAssignment(
                    assignment_id=f"asg_{uuid.uuid4().hex[:10]}",
                    shift_id=shift.shift_id,
                    driver_id=driver_id,
                    assignment_status=ShiftAssignmentStatus.ASSIGNED.value,
                    assigned_at=now,
                    assigned_by="fleet_manager",
                    created_at=now,
                    updated_at=now,
                )
            )

        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Shift creation conflicted with existing record") from exc
        db.refresh(shift)

        res = self.serialize_shift(db, shift)
        self._broadcast("shift_created", res.model_dump(mode="json"))
        if res.status == ScheduledShiftStatus.ACTIVE.value:
            self._broadcast("shift_started", res.model_dump(mode="json"))
        return res

    def get_shift(self, db: Session, shift_id: str) -> Shift:
        shift = db.get(Shift, shift_id)
        if shift is None:
            raise NotFoundError(f"Shift '{shift_id}' not found")
        return shift

    def list_shifts(
        self,
        db: Session,
        *,
        status: Optional[str] = None,
        driver_id: Optional[str] = None,
        from_time: Optional[datetime] = None,
        to_time: Optional[datetime] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Tuple[List[ShiftResponse], int]:
        stmt = select(Shift)
        if status is not None:
            stmt = stmt.where(Shift.status == status)
        if driver_id is not None:
            stmt = (
                stmt.join(ShiftAssignment, ShiftAssignment.shift_id == Shift.shift_id)
                .where(
                    ShiftAssignment.driver_id == driver_id,
                    ShiftAssignment.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value,
                )
                .distinct()
            )
        if from_time is not None:
            stmt = stmt.where(Shift.end_time >= ensure_utc(from_time))
        if to_time is not None:
            stmt = stmt.where(Shift.start_time <= ensure_utc(to_time))

        rows = list(db.scalars(stmt.order_by(Shift.start_time.desc())))
        total = len(rows)
        paged = rows[offset : offset + limit]
        return [self.serialize_shift(db, item) for item in paged], total

    def update_shift(
        self, db: Session, shift_id: str, payload: ShiftUpdate
    ) -> ShiftResponse:
        _acquire_write_lock(db)
        shift = self.get_shift(db, shift_id)
        prev_status = shift.status

        new_start = ensure_utc(payload.start_time) or ensure_utc(shift.start_time)
        new_end = ensure_utc(payload.end_time) or ensure_utc(shift.end_time)
        assert new_start is not None and new_end is not None

        if payload.break_schedule is not None:
            breaks_to_check = payload.break_schedule
        else:
            breaks_to_check = [
                BreakWindowPayload(
                    break_id=b.get("break_id"),
                    label=str(b.get("label", "Scheduled Break")),
                    start_time=datetime.fromisoformat(str(b["start_time"])),
                    end_time=datetime.fromisoformat(str(b["end_time"])),
                )
                for b in (shift.break_schedule or [])
            ]

        self._validate_duration_and_breaks(new_start, new_end, breaks_to_check)

        if payload.start_time is not None or payload.end_time is not None:
            active_assignments = list(
                db.scalars(
                    select(ShiftAssignment).where(
                        ShiftAssignment.shift_id == shift_id,
                        ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
                    )
                )
            )
            for asgn in active_assignments:
                conflict = self._check_driver_shift_overlap(
                    db,
                    asgn.driver_id,
                    new_start,
                    new_end,
                    exclude_shift_id=shift_id,
                )
                if conflict is not None:
                    raise ConflictError(
                        f"Updated window overlaps shift '{conflict.shift_id}' for driver '{asgn.driver_id}'"
                    )

        if payload.shift_name is not None:
            shift.shift_name = payload.shift_name
        shift.start_time = new_start
        shift.end_time = new_end
        if payload.required_drivers is not None:
            shift.required_drivers = payload.required_drivers
        if payload.vehicle_id is not None:
            shift.vehicle_id = payload.vehicle_id
        if payload.required_qualification is not None:
            shift.required_qualification = payload.required_qualification
        if payload.break_schedule is not None:
            shift.break_schedule = self._serialize_breaks(payload.break_schedule)
        if payload.status is not None:
            shift.status = payload.status.value
        if payload.notes is not None:
            shift.notes = payload.notes
        shift.updated_at = utc_now()

        db.commit()
        db.refresh(shift)

        res = self.serialize_shift(db, shift)
        payload_json = res.model_dump(mode="json")
        self._broadcast("shift_updated", payload_json)
        if (
            prev_status != ScheduledShiftStatus.ACTIVE.value
            and res.status == ScheduledShiftStatus.ACTIVE.value
        ):
            self._broadcast("shift_started", payload_json)
        elif (
            prev_status != ScheduledShiftStatus.COMPLETED.value
            and res.status == ScheduledShiftStatus.COMPLETED.value
        ):
            self._broadcast("shift_completed", payload_json)
        return res

    def assign_driver(
        self, db: Session, shift_id: str, payload: ShiftAssignDriverRequest
    ) -> ShiftResponse:
        """Transactionally assign a driver to a shift, preventing overlaps."""
        _acquire_write_lock(db)
        shift = self.get_shift(db, shift_id)
        if shift.status in {
            ScheduledShiftStatus.CANCELLED.value,
            ScheduledShiftStatus.COMPLETED.value,
        }:
            raise ConflictError(
                f"Cannot assign drivers to shift '{shift_id}' in status '{shift.status}'"
            )

        driver = db.get(Driver, payload.driver_id)
        if driver is None:
            raise NotFoundError(f"Driver '{payload.driver_id}' not found")

        existing = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.shift_id == shift_id,
                ShiftAssignment.driver_id == payload.driver_id,
                ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
            )
        )
        if existing is not None:
            raise ConflictError(
                f"Driver '{payload.driver_id}' is already assigned to shift '{shift_id}'"
            )

        conflict = self._check_driver_shift_overlap(
            db,
            payload.driver_id,
            shift.start_time,
            shift.end_time,
            exclude_shift_id=shift_id,
        )
        if conflict is not None:
            raise ConflictError(
                f"Driver '{payload.driver_id}' overlaps existing shift '{conflict.shift_id}' ({conflict.shift_name})"
            )

        now = utc_now()
        asgn = ShiftAssignment(
            assignment_id=f"asg_{uuid.uuid4().hex[:10]}",
            shift_id=shift_id,
            driver_id=payload.driver_id,
            assignment_status=ShiftAssignmentStatus.ASSIGNED.value,
            assigned_at=now,
            assigned_by=payload.actor_id,
            notes=payload.notes,
            created_at=now,
            updated_at=now,
        )
        db.add(asgn)
        shift.updated_at = now
        db.commit()

        res = self.serialize_shift(db, shift)
        self._broadcast(
            "driver_assignment_changed",
            {
                "action": "assigned",
                "shift_id": shift_id,
                "driver_id": payload.driver_id,
                "assignment_id": asgn.assignment_id,
                "shift": res.model_dump(mode="json"),
            },
        )
        return res

    def unassign_driver(
        self, db: Session, shift_id: str, driver_id: str
    ) -> ShiftResponse:
        _acquire_write_lock(db)
        shift = self.get_shift(db, shift_id)
        asgn = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.shift_id == shift_id,
                ShiftAssignment.driver_id == driver_id,
                ShiftAssignment.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value,
            )
        )
        if asgn is None:
            raise NotFoundError(
                f"Driver '{driver_id}' is not actively assigned to shift '{shift_id}'"
            )

        now = utc_now()
        asgn.assignment_status = ShiftAssignmentStatus.UNASSIGNED.value
        asgn.updated_at = now
        shift.updated_at = now
        db.commit()

        res = self.serialize_shift(db, shift)
        self._broadcast(
            "driver_assignment_changed",
            {
                "action": "unassigned",
                "shift_id": shift_id,
                "driver_id": driver_id,
                "assignment_id": asgn.assignment_id,
                "shift": res.model_dump(mode="json"),
            },
        )
        return res

    def check_in(
        self, db: Session, shift_id: str, payload: ShiftCheckActionRequest
    ) -> ShiftResponse:
        _acquire_write_lock(db)
        shift = self.get_shift(db, shift_id)
        if shift.status == ScheduledShiftStatus.CANCELLED.value:
            raise ConflictError(f"Shift '{shift_id}' is CANCELLED")

        asgn = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.shift_id == shift_id,
                ShiftAssignment.driver_id == payload.driver_id,
                ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
            )
        )
        if asgn is None:
            raise NotFoundError(
                f"Driver '{payload.driver_id}' has no active assignment for shift '{shift_id}'"
            )
        if asgn.assignment_status == ShiftAssignmentStatus.CHECKED_IN.value:
            raise ConflictError(
                f"Driver '{payload.driver_id}' is already checked in for shift '{shift_id}'"
            )

        ts = ensure_utc(payload.timestamp) or utc_now()
        asgn.assignment_status = ShiftAssignmentStatus.CHECKED_IN.value
        asgn.checked_in_at = ts
        if payload.notes:
            asgn.notes = payload.notes
        asgn.updated_at = utc_now()

        started_transition = False
        if shift.status == ScheduledShiftStatus.SCHEDULED.value:
            shift.status = ScheduledShiftStatus.ACTIVE.value
            started_transition = True
        shift.updated_at = utc_now()

        driver = db.get(Driver, payload.driver_id)
        if driver is not None and driver.shift_status == ShiftStatus.OFF_DUTY.value:
            driver.shift_status = ShiftStatus.ON_DUTY.value
            driver.updated_at = utc_now()

        db.commit()
        res = self.serialize_shift(db, shift)
        res_json = res.model_dump(mode="json")

        if started_transition:
            self._broadcast("shift_started", res_json)
        self._broadcast(
            "driver_checked_in",
            {
                "shift_id": shift_id,
                "driver_id": payload.driver_id,
                "checked_in_at": ts.isoformat(),
                "shift": res_json,
            },
        )
        return res

    def check_out(
        self, db: Session, shift_id: str, payload: ShiftCheckActionRequest
    ) -> ShiftResponse:
        _acquire_write_lock(db)
        shift = self.get_shift(db, shift_id)
        asgn = db.scalar(
            select(ShiftAssignment).where(
                ShiftAssignment.shift_id == shift_id,
                ShiftAssignment.driver_id == payload.driver_id,
                ShiftAssignment.assignment_status == ShiftAssignmentStatus.CHECKED_IN.value,
            )
        )
        if asgn is None:
            raise ConflictError(
                f"Driver '{payload.driver_id}' is not currently checked in for shift '{shift_id}'"
            )

        ts = ensure_utc(payload.timestamp) or utc_now()
        checked_in_at = ensure_utc(asgn.checked_in_at)
        if checked_in_at is not None and ts < checked_in_at:
            raise ValidationError("Check-out time cannot precede check-in time")

        asgn.assignment_status = ShiftAssignmentStatus.CHECKED_OUT.value
        asgn.checked_out_at = ts
        if payload.notes:
            asgn.notes = payload.notes
        asgn.updated_at = utc_now()
        shift.updated_at = utc_now()
        db.flush()

        remaining_checked_in = list(
            db.scalars(
                select(ShiftAssignment).where(
                    ShiftAssignment.shift_id == shift_id,
                    ShiftAssignment.assignment_status.in_(ACTIVE_ASSIGNMENT_STATES),
                )
            )
        )
        completed_transition = False
        if (
            shift.status == ScheduledShiftStatus.ACTIVE.value
            and len(remaining_checked_in) == 0
        ):
            shift.status = ScheduledShiftStatus.COMPLETED.value
            completed_transition = True

        driver = db.get(Driver, payload.driver_id)
        if driver is not None:
            driver.shift_status = ShiftStatus.OFF_DUTY.value
            driver.updated_at = utc_now()

        db.commit()
        res = self.serialize_shift(db, shift)
        res_json = res.model_dump(mode="json")

        self._broadcast(
            "driver_checked_out",
            {
                "shift_id": shift_id,
                "driver_id": payload.driver_id,
                "checked_out_at": ts.isoformat(),
                "shift": res_json,
            },
        )
        if completed_transition:
            self._broadcast("shift_completed", res_json)
        return res

    def get_analytics_summary(
        self, db: Session, *, now: Optional[datetime] = None
    ) -> ShiftAnalyticsSummary:
        ref_now = ensure_utc(now) or utc_now()
        shifts = list(db.scalars(select(Shift).options(selectinload(Shift.assignments))))

        scheduled_count = 0
        active_count = 0
        completed_count = 0
        cancelled_count = 0
        total_required = 0
        total_assigned = 0
        active_assigned = 0
        checked_in_active = 0
        missed_check_in = 0
        drivers_on_break_ids = set()

        for shift in shifts:
            if shift.status == ScheduledShiftStatus.SCHEDULED.value:
                scheduled_count += 1
            elif shift.status == ScheduledShiftStatus.ACTIVE.value:
                active_count += 1
            elif shift.status == ScheduledShiftStatus.COMPLETED.value:
                completed_count += 1
            elif shift.status == ScheduledShiftStatus.CANCELLED.value:
                cancelled_count += 1

            non_unassigned = [
                a
                for a in shift.assignments
                if a.assignment_status != ShiftAssignmentStatus.UNASSIGNED.value
            ]

            if shift.status in ACTIVE_SHIFT_STATES:
                total_required += shift.required_drivers
                total_assigned += len(non_unassigned)

                # Check if active break window applies right now
                in_break_window = any(
                    ensure_utc(datetime.fromisoformat(str(b["start_time"])))
                    <= ref_now
                    <= ensure_utc(datetime.fromisoformat(str(b["end_time"])))
                    for b in (shift.break_schedule or [])
                    if "start_time" in b and "end_time" in b
                )

                for asgn in non_unassigned:
                    if shift.status == ScheduledShiftStatus.ACTIVE.value:
                        active_assigned += 1
                        if asgn.assignment_status == ShiftAssignmentStatus.CHECKED_IN.value:
                            checked_in_active += 1
                    if self._is_missed_checkin(shift, asgn, ref_now):
                        missed_check_in += 1
                    if (
                        in_break_window
                        and asgn.assignment_status == ShiftAssignmentStatus.CHECKED_IN.value
                    ):
                        drivers_on_break_ids.add(asgn.driver_id)

        for drv in db.scalars(
            select(Driver).where(Driver.shift_status == ShiftStatus.BREAK.value)
        ):
            drivers_on_break_ids.add(drv.driver_id)

        coverage_pct = (
            min(100.0, round(100.0 * total_assigned / total_required, 1))
            if total_required > 0
            else 0.0
        )
        utilization_pct = (
            round(100.0 * checked_in_active / active_assigned, 1)
            if active_assigned > 0
            else 0.0
        )

        return ShiftAnalyticsSummary(
            scheduled_count=scheduled_count,
            active_count=active_count,
            completed_count=completed_count,
            cancelled_count=cancelled_count,
            total_assigned_slots=total_assigned,
            total_required_slots=total_required,
            coverage_pct=coverage_pct,
            checked_in_active_count=checked_in_active,
            missed_check_in_count=missed_check_in,
            utilization_pct=utilization_pct,
            drivers_on_break_count=len(drivers_on_break_ids),
            timestamp=ref_now,
        )
