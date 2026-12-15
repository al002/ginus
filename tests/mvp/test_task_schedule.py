from datetime import datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ginus.api.schemas import TaskInput
from ginus.limits import MAX_MESSAGE_CHARS
from ginus.services.task_schedule import ScheduleRule, next_run_after, utc_text


@pytest.mark.parametrize(
    "frequency, weekday, local, zone, after, expected",
    [
        (
            "daily",
            None,
            "09:00",
            "Asia/Shanghai",
            "2026-12-15T00:59:59Z",
            "2026-12-15T01:00Z",
        ),
        (
            "weekdays",
            None,
            "09:00",
            "Asia/Shanghai",
            "2026-12-18T01:00Z",
            "2026-12-21T01:00Z",
        ),
        (
            "weekly",
            1,
            "09:00",
            "Asia/Shanghai",
            "2026-12-21T01:00Z",
            "2026-12-28T01:00Z",
        ),
        (
            "daily",
            None,
            "02:30",
            "America/New_York",
            "2026-03-08T05:00Z",
            "2026-03-09T06:30Z",
        ),
        (
            "weekly",
            7,
            "02:30",
            "America/New_York",
            "2026-03-01T07:30Z",
            "2026-03-15T06:30Z",
        ),
        (
            "daily",
            None,
            "01:30",
            "America/New_York",
            "2026-11-01T04:00Z",
            "2026-11-01T05:30Z",
        ),
        (
            "daily",
            None,
            "01:30",
            "America/New_York",
            "2026-11-01T05:45Z",
            "2026-11-02T06:30Z",
        ),
        (
            "daily",
            None,
            "00:00",
            "Asia/Kathmandu",
            "2026-12-31T23:59+05:45",
            "2026-12-31T18:15Z",
        ),
        ("daily", None, "00:00", "UTC", "2026-12-31T23:59Z", "2027-01-01T00:00Z"),
    ],
)
def test_next_run(frequency, weekday, local, zone, after, expected):
    rule = ScheduleRule(
        frequency=frequency, weekday=weekday, local_time=local, timezone=zone
    )
    assert next_run_after(
        rule, after=datetime.fromisoformat(after)
    ) == datetime.fromisoformat(expected)


def test_timestamp_format_and_naive_clock():
    assert (
        utc_text(datetime.fromisoformat("2026-12-15T09:00+08:00"))
        == "2026-12-15T01:00:00.000000+00:00"
    )
    naive = datetime(2026, 1, 1)
    with pytest.raises(ValueError):
        utc_text(naive)
    rule = ScheduleRule(
        frequency="daily", weekday=None, local_time="00:00", timezone="UTC"
    )
    with pytest.raises(ValueError):
        next_run_after(rule, after=naive)


@pytest.fixture
def payload():
    return {
        "name": "  简报 ",
        "prompt": "  新闻\n摘要 ",
        "provider_id": str(uuid4()),
        "model": " model ",
        "agent_type": "ask",
        "frequency": "daily",
        "weekday": None,
        "local_time": "09:00",
        "timezone": " Asia/Shanghai ",
        "enabled": True,
    }


def test_input_normalizes_only_text_fields(payload):
    task = TaskInput.model_validate(payload)
    assert (task.name, task.prompt, task.model, task.timezone) == (
        "简报",
        "新闻\n摘要",
        "model",
        "Asia/Shanghai",
    )
    for field in payload:
        with pytest.raises(ValidationError):
            TaskInput.model_validate({k: v for k, v in payload.items() if k != field})


@pytest.mark.parametrize(
    "change",
    [
        {"local_time": value}
        for value in ("9:00", "24:00", "09:60", "09:00:00", "0９:00")
    ]
    + [
        {"frequency": "weekly", "weekday": value}
        for value in (None, 0, 8, True, 1.0, "1")
    ]
    + [
        {"weekday": 1},
        {"frequency": "monthly"},
        {"timezone": "Missing/Place"},
        {"timezone": "../UTC"},
        {"timezone": "UTC\0"},
        {"enabled": 1},
        {"enabled": "yes"},
        {"provider_id": "not-uuid"},
        {"agent_type": "unknown"},
        {"name": " \t "},
        {"name": "a" * 161},
        {"model": "a" * 201},
        {"prompt": "a" * (MAX_MESSAGE_CHARS + 1)},
        {"prompt": "x\0y"},
        {"next_run_at": None},
        {"task_id": "injected"},
    ],
)
def test_invalid_input(payload, change):
    with pytest.raises(ValidationError):
        TaskInput.model_validate(payload | change)
