"""Pure timezone-aware SLA calculation engine for LokSuno O5."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Kolkata"
DEFAULT_WORKING_DAYS: tuple[int, ...] = (1, 2, 3, 4, 5)
DEFAULT_CRITICAL_ACK_HOURS = 4


@dataclass(frozen=True)
class SlaComputationResult:
    """Computed SLA deadlines and calendar attribution."""

    sla_due_at: datetime
    critical_ack_due_at: datetime | None
    calendar_version: str
    timezone: str
    is_24x7_exempt: bool
    working_days_required: int
    holidays_skipped: tuple[date, ...]
    non_working_days_skipped: int


def compute_sla_deadlines(
    submitted_at: datetime,
    sla_days: int,
    priority: str,
    *,
    working_days: tuple[int, ...] = DEFAULT_WORKING_DAYS,
    is_24x7_exempt: bool = False,
    holidays: frozenset[date] = frozenset(),
    timezone_name: str = DEFAULT_TIMEZONE,
    calendar_version: str = "DEFAULT-IST-V1",
    critical_ack_hours: int = DEFAULT_CRITICAL_ACK_HOURS,
) -> SlaComputationResult:
    """Calculate deterministic resolution deadline and optional 24x7 critical ack due time."""
    if sla_days <= 0:
        raise ValueError("sla_days must be greater than zero")

    aware_start = submitted_at if submitted_at.tzinfo else submitted_at.replace(tzinfo=UTC)
    tz = ZoneInfo(timezone_name)
    local_start = aware_start.astimezone(tz)

    critical_ack_due_at: datetime | None = None
    if priority.upper() == "CRITICAL":
        # Critical acknowledgment always ticks 24x7 regardless of department holiday calendars.
        critical_ack_due_at = (aware_start + timedelta(hours=critical_ack_hours)).astimezone(UTC)

    if is_24x7_exempt:
        local_due = local_start + timedelta(days=sla_days)
        return SlaComputationResult(
            sla_due_at=local_due.astimezone(UTC),
            critical_ack_due_at=critical_ack_due_at,
            calendar_version=calendar_version,
            timezone=timezone_name,
            is_24x7_exempt=True,
            working_days_required=sla_days,
            holidays_skipped=(),
            non_working_days_skipped=0,
        )

    allowed_weekdays = set(working_days or DEFAULT_WORKING_DAYS)
    cursor_date = local_start.date()
    counted = 0
    non_working_skipped = 0
    holidays_hit: list[date] = []

    while counted < sla_days:
        cursor_date = cursor_date + timedelta(days=1)
        if cursor_date in holidays:
            non_working_skipped += 1
            holidays_hit.append(cursor_date)
            continue
        if cursor_date.isoweekday() not in allowed_weekdays:
            non_working_skipped += 1
            continue
        counted += 1

    local_due = datetime.combine(cursor_date, local_start.timetz())
    return SlaComputationResult(
        sla_due_at=local_due.astimezone(UTC),
        critical_ack_due_at=critical_ack_due_at,
        calendar_version=calendar_version,
        timezone=timezone_name,
        is_24x7_exempt=False,
        working_days_required=sla_days,
        holidays_skipped=tuple(holidays_hit),
        non_working_days_skipped=non_working_skipped,
    )


def evaluate_sla_health(
    due_at: datetime | None,
    reference_now: datetime,
    *,
    canonical_status: str,
    resolved_at: datetime | None = None,
    warning_hours: int = 24,
) -> str:
    """Classify current SLA status badge."""
    if due_at is None:
        return "ON_TRACK"

    ref = reference_now if reference_now.tzinfo else reference_now.replace(tzinfo=UTC)
    due = due_at if due_at.tzinfo else due_at.replace(tzinfo=UTC)

    if canonical_status in {"RESOLVED", "CLOSED"}:
        done_at = resolved_at or ref
        done_aware = done_at if done_at.tzinfo else done_at.replace(tzinfo=UTC)
        return "RESOLVED_ON_TIME" if done_aware <= due else "RESOLVED_LATE"

    remaining_seconds = (due - ref).total_seconds()
    if remaining_seconds < 0:
        return "OVERDUE"
    if remaining_seconds <= warning_hours * 3600:
        return "APPROACHING_DUE"
    return "ON_TRACK"
