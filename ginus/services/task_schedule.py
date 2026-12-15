"""Validated task configuration and local-calendar scheduling."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from ginus.limits import MAX_MESSAGE_CHARS
from ginus.persistence.records import AgentMode, Frequency, Task

CleanText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")
]


class ScheduleRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    frequency: Frequency
    weekday: Annotated[int, Field(strict=True, ge=1, le=7)] | None
    local_time: Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
    timezone: CleanText

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, OSError, ZoneInfoNotFoundError) as error:
            raise ValueError("Invalid IANA timezone") from error
        return value

    @model_validator(mode="after")
    def validate_rule(self) -> Self:
        if (self.frequency == "weekly") != (self.weekday is not None):
            raise ValueError("weekday is required only for weekly tasks")
        return self

    @classmethod
    def from_task(cls, task: Task) -> "ScheduleRule":
        return ScheduleRule(
            frequency=task["frequency"],
            weekday=task["weekday"],
            local_time=task["local_time"],
            timezone=task["timezone"],
        )


class TaskConfig(ScheduleRule):
    name: Annotated[CleanText, Field(max_length=160)]
    prompt: Annotated[CleanText, Field(max_length=MAX_MESSAGE_CHARS)]
    provider_id: UUID
    model: Annotated[CleanText, Field(max_length=200)]
    agent_type: AgentMode
    enabled: StrictBool


def _as_utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Expected a timezone-aware datetime")
    return value.astimezone(UTC)


def utc_text(value: datetime) -> str:
    return _as_utc(value).isoformat(timespec="microseconds")


def first_instant(day: date, local_time: time, zone: ZoneInfo) -> datetime | None:
    """Resolve a wall time, skipping gaps and choosing the first fold only."""
    wall = datetime.combine(day, local_time)
    candidates = set()
    for fold in (0, 1):
        instant = wall.replace(tzinfo=zone, fold=fold).astimezone(UTC)
        if instant.astimezone(zone).replace(tzinfo=None) == wall:
            candidates.add(instant)
    return min(candidates, default=None)


def next_run_after(rule: ScheduleRule, *, after: datetime) -> datetime:
    """Return a UTC instant strictly after the reference time."""
    reference = _as_utc(after)
    zone = ZoneInfo(rule.timezone)
    wall_time = time.fromisoformat(rule.local_time)
    day = reference.astimezone(zone).date()
    # A weekly occurrence can be skipped entirely during a DST transition.
    while True:
        if rule.frequency == "weekly":
            assert rule.weekday is not None
            day += timedelta(days=(rule.weekday - day.isoweekday()) % 7)
        elif rule.frequency == "weekdays" and day.isoweekday() > 5:
            day += timedelta(days=8 - day.isoweekday())
        instant = first_instant(day, wall_time, zone)
        if instant is not None and instant > reference:
            return instant
        day += timedelta(days=1)


def planned_time(
    previous: Task | None, values: TaskConfig, *, now: datetime
) -> str | None:
    """A content edit must preserve even an overdue, unclaimed occurrence."""
    if not values.enabled:
        return None
    if (
        previous
        and previous["enabled"]
        and (
            previous["frequency"] == values.frequency
            and previous["weekday"] == values.weekday
            and previous["local_time"] == values.local_time
            and previous["timezone"] == values.timezone
        )
    ):
        return previous["next_run_at"]
    return utc_text(next_run_after(values, after=now))
