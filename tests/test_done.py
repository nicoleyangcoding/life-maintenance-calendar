import datetime as dt
from pathlib import Path

import pytest

from lifecal.cli import main
from lifecal.edit import next_date
from lifecal.ics import render
from lifecal.model import Interval, Task, load

D = dt.date

LIFE = """\
# Our house
tasks:
  - name: Replace HVAC air filter
    every: 3 months
    start: 2026-01-01   # first of the month
    notes: 16x25x1

  - start: "2025-05-20"
    name: Flush water heater
    every: yearly

  - name: Passport expires
    due: 2026-02-01
"""


@pytest.fixture
def life(tmp_path: Path) -> Path:
    path = tmp_path / "life.yml"
    path.write_bytes(LIFE.encode())
    return path


def test_done_moves_the_date_and_keeps_the_rest(life: Path, capsys):
    assert main(["done", "replace hvac AIR filter", str(life), "--on", "2026-04-10"]) == 0
    assert "done 2026-04-10, next due 2026-07-10" in capsys.readouterr().out
    assert life.read_bytes().decode() == LIFE.replace(
        "start: 2026-01-01   # first of the month\n",
        "start: 2026-07-10   # first of the month\n    last_done: 2026-04-10\n",
    )


def test_done_again_updates_last_done(life: Path):
    assert main(["done", "water heater", str(life), "--on", "2026-05-25"]) == 0
    assert main(["done", "water heater", str(life), "--on", "2026-06-02"]) == 0
    text = life.read_text()
    assert text.count("last_done") == 1
    task = load(life).tasks[1]
    assert (task.start, task.last_done) == (D(2027, 6, 2), D(2026, 6, 2))


def test_done_defaults_to_today(life: Path):
    before = D.today()
    assert main(["done", "water heater", str(life)]) == 0
    assert before <= load(life).tasks[1].last_done <= D.today()


def test_one_off_tasks_need_a_new_date(life: Path, capsys):
    assert main(["done", "passport", str(life), "--on", "2026-01-20"]) == 1
    assert "only happens once" in capsys.readouterr().err
    assert life.read_text() == LIFE
    assert main(["done", "passport", str(life), "--on", "2026-01-20", "--next", "2036-01-20"]) == 0
    task = load(life).tasks[2]
    assert (task.start, task.last_done) == (D(2036, 1, 20), D(2026, 1, 20))


def test_name_must_match_one_task(life: Path, capsys):
    assert main(["done", "gutters", str(life)]) == 1
    assert "no task matches 'gutters'" in capsys.readouterr().err
    assert main(["done", "re", str(life)]) == 1
    err = capsys.readouterr().err
    assert "more than one task" in err and "'Passport expires'" in err
    assert main(["done", "", str(life)]) == 1
    assert life.read_text() == LIFE


def test_rejects_dates_that_make_no_sense(life: Path, capsys):
    assert main(["done", "water heater", str(life), "--on", "2999-01-01"]) == 2
    assert main(["done", "water heater", str(life), "--on", "2026-05-01", "--next", "2026-05-01"]) == 2
    with pytest.raises(SystemExit):
        main(["done", "water heater", str(life), "--on", "yesterday"])
    assert "Use YYYY-MM-DD" in capsys.readouterr().err
    assert life.read_text() == LIFE


def test_stops_at_until(tmp_path: Path, capsys):
    life = tmp_path / "life.yml"
    life.write_text(
        "tasks:\n  - name: Checkup\n    every: 2 months\n    start: 2026-01-10\n    until: 2026-05-01\n"
    )
    before = life.read_text()
    assert main(["done", "checkup", str(life), "--on", "2026-03-10"]) == 1
    assert "ends on 2026-05-01" in capsys.readouterr().err
    assert life.read_text() == before


def test_keeps_crlf_and_missing_final_newline(tmp_path: Path):
    life = tmp_path / "life.yml"
    life.write_bytes(b"tasks:\r\n- name: Filter\r\n  every: monthly\r\n  start: 2026-01-01")
    assert main(["done", "filter", str(life), "--on", "2026-02-03"]) == 0
    assert life.read_bytes() == (
        b"tasks:\r\n- name: Filter\r\n  every: monthly\r\n  start: 2026-03-03\r\n  last_done: 2026-02-03"
    )


def test_inline_tasks(tmp_path: Path):
    life = tmp_path / "life.yml"
    life.write_text("tasks:\n  - {name: Filter, every: monthly, start: 2026-01-01, notes: hall}\n")
    assert main(["done", "filter", str(life), "--on", "2026-02-03"]) == 0
    assert "start: 2026-03-03, last_done: 2026-02-03, notes: hall}" in life.read_text()


def test_leaves_shared_dates_alone(tmp_path: Path, capsys):
    life = tmp_path / "life.yml"
    life.write_text(
        "tasks:\n"
        "  - name: Filter\n    every: monthly\n    start: &first 2026-01-01\n"
        "  - name: Alarms\n    every: monthly\n    start: *first\n"
    )
    before = life.read_text()
    assert main(["done", "alarms", str(life), "--on", "2026-02-03"]) == 1
    assert "nothing was changed" in capsys.readouterr().err
    assert life.read_text() == before


def test_next_date_avoids_days_some_months_lack():
    assert next_date(Task("x", D(2026, 1, 1), Interval(1, "month")), D(2026, 3, 31)) == D(2026, 4, 28)
    assert next_date(Task("x", D(2026, 1, 1), Interval(4, "year")), D(2024, 2, 29)) == D(2028, 2, 28)
    assert next_date(Task("x", D(2026, 1, 1), Interval(2, "week")), D(2026, 3, 31)) == D(2026, 4, 14)


def test_calendar_shows_last_done(life: Path):
    assert main(["done", "air filter", str(life), "--on", "2026-04-10"]) == 0
    assert "DESCRIPTION:Repeats every 3 months. Last done 2026-04-10.\\n\\n16x25x1" in render(load(life))
