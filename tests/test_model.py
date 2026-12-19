import datetime as dt

import pytest
import yaml

from lifecal.model import ConfigError, Interval, parse, parse_interval, parse_remind, parse_time


def test_parse_interval():
    assert parse_interval("3 months") == Interval(3, "month")
    assert parse_interval("1 Year") == Interval(1, "year")
    assert parse_interval("weekly") == Interval(1, "week")
    assert parse_interval("quarterly") == Interval(3, "month")
    with pytest.raises(ValueError):
        parse_interval("sometimes")
    with pytest.raises(ValueError):
        parse_interval("0 days")


def test_parse_remind():
    assert parse_remind("2 weeks before") == 14
    assert parse_remind("1 month before") == 30
    assert parse_remind("same day") == 0
    assert parse_remind("none") is None
    assert parse_remind(False) is None
    with pytest.raises(ValueError):
        parse_remind("soonish")


def test_parse_time():
    assert parse_time("09:00") == dt.time(9, 0)
    assert parse_time("18:30") == dt.time(18, 30)
    assert parse_time("9am") == dt.time(9, 0)
    assert parse_time("12am") == dt.time(0, 0)
    assert parse_time("12:15 PM") == dt.time(12, 15)
    assert parse_time("6:45pm") == dt.time(18, 45)
    for bad in ("9", "25:00", "9:75", "13pm", "noon", 2000, True):
        with pytest.raises(ValueError):
            parse_time(bad)


def test_parse_time_unquoted_yaml():
    data = yaml.safe_load("a: 9:00\nb: 21:30\nc: '7:05'")
    assert parse_time(data["a"]) == dt.time(9, 0)
    assert parse_time(data["b"]) == dt.time(21, 30)
    assert parse_time(data["c"]) == dt.time(7, 5)


def test_remind_at_default_and_override():
    cal = parse(
        {
            "calendar": {"remind_at": "08:00"},
            "tasks": [
                {"name": "Filter", "every": "3 months", "start": "2026-11-01"},
                {"name": "Passport", "due": "2030-05-01", "remind_at": "6pm"},
            ],
        }
    )
    filt, passport = cal.tasks
    assert filt.remind_at == dt.time(8, 0)
    assert passport.remind_at == dt.time(18, 0)
    assert parse({"tasks": [{"name": "X", "due": "2030-05-01"}]}).tasks[0].remind_at is None


def test_bad_remind_at_is_reported():
    with pytest.raises(ConfigError) as err:
        parse(
            {
                "calendar": {"remind_at": "lunchtime"},
                "tasks": [{"name": "X", "due": "2030-05-01", "remind_at": "26:00"}],
            }
        )
    assert len(err.value.problems) == 2
    assert err.value.problems[0].startswith("calendar.remind_at:")


def test_parse_valid_file():
    cal = parse(
        {
            "calendar": {"name": "Home", "remind": "3 days before"},
            "tasks": [
                {"name": "Filter", "every": "3 months", "start": dt.date(2026, 11, 1)},
                {"name": "Passport", "due": "2030-05-01", "remind": "none"},
            ],
        }
    )
    assert cal.name == "Home"
    filt, passport = cal.tasks
    assert filt.every == Interval(3, "month") and filt.remind_days == 3
    assert passport.start == dt.date(2030, 5, 1) and passport.remind_days is None


def test_collects_every_problem():
    with pytest.raises(ConfigError) as err:
        parse(
            {
                "tasks": [
                    {"name": "No date"},
                    {"name": "Both", "every": "1 year", "due": "2030-01-01"},
                    {"name": "No start", "every": "1 year"},
                    {"name": "Bad date", "due": "next tuesday"},
                    {"name": "Typo", "due": "2030-01-01", "remindd": "1 day"},
                ]
            }
        )
    assert len(err.value.problems) == 5


def test_rejects_empty_and_wrong_shape():
    for data in (None, [], {"tasks": []}, {"tasks": "x"}):
        with pytest.raises(ConfigError):
            parse(data)


def test_warns_on_late_month_start():
    cal = parse({"tasks": [{"name": "Rent", "every": "monthly", "start": "2026-01-31"}]})
    assert cal.warnings
    cal = parse({"tasks": [{"name": "Tags", "every": "yearly", "start": "2027-06-30"}]})
    assert not cal.warnings
    cal = parse({"tasks": [{"name": "Leap", "every": "yearly", "start": "2028-02-29"}]})
    assert cal.warnings


def test_warns_when_due_date_has_passed():
    data = {"tasks": [{"name": "Renew passport", "due": "2026-03-01"}]}
    cal = parse(data, today=dt.date(2026, 3, 2))
    assert len(cal.warnings) == 1
    assert "Renew passport" in cal.warnings[0] and "2026-03-01 has already passed" in cal.warnings[0]
    assert cal.tasks  # still loads, so the calendar keeps building
    assert not parse(data, today=dt.date(2026, 3, 1)).warnings
