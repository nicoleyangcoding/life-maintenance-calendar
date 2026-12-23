import datetime as dt
import io
from pathlib import Path

import pytest

from lifecal.cli import main
from lifecal.model import Interval, load

D = dt.date
NEXT_YEAR = D.today().year + 1

LIFE = """\
# Our house
calendar:
  remind: 2 weeks before

tasks:
  - name: Replace HVAC air filter
    every: 3 months
    start: 2026-01-01   # first of the month

  - name: Flush water heater
    every: yearly
    start: 2025-05-20

# Car stuff lives in car.yml
"""


@pytest.fixture
def life(tmp_path: Path) -> Path:
    path = tmp_path / "life.yml"
    path.write_text(LIFE)
    return path


def answer(monkeypatch, *lines: str) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("".join(f"{line}\n" for line in lines)))


def test_asks_for_a_repeating_task(life: Path, monkeypatch, capsys):
    answer(monkeypatch, "Clean gutters", "6 months", "2027-04-01", "", "Front and back")
    assert main(["add", str(life)]) == 0
    assert "Added 'Clean gutters'" in capsys.readouterr().out
    assert life.read_text() == LIFE.replace(
        "    start: 2025-05-20\n",
        "    start: 2025-05-20\n"
        "  - name: Clean gutters\n"
        "    every: 6 months\n"
        "    start: 2027-04-01\n"
        "    notes: Front and back\n",
    )
    task = load(life).tasks[-1]
    assert (task.every, task.remind_days, task.notes) == (Interval(6, "month"), 14, "Front and back")


def test_asks_for_a_one_off_date(life: Path, monkeypatch):
    answer(monkeypatch, "Passport expires", "", f"{NEXT_YEAR}-03-01", "9 months before", "")
    assert main(["add", str(life)]) == 0
    task = load(life).tasks[-1]
    assert (task.start, task.repeats, task.remind_days) == (D(NEXT_YEAR, 3, 1), False, 270)
    assert "notes" not in life.read_text()


def test_asks_again_after_a_bad_answer(life: Path, monkeypatch, capsys):
    answer(
        monkeypatch,
        "",
        "flush WATER heater",
        "Test alarms",
        "every so often",
        "monthly",
        "soon",
        "",
        "whenever",
        "none",
        "",
    )
    assert main(["add", str(life)]) == 0
    err = capsys.readouterr().err
    assert "Give the task a name." in err
    assert "already a task called 'flush WATER heater'" in err
    assert "is not an interval" in err and "is not a date" in err and "is not a reminder" in err
    task = load(life).tasks[-1]
    assert (task.name, task.start, task.remind_days) == ("Test alarms", D.today(), None)


def test_rejects_a_past_one_off_date(life: Path, monkeypatch, capsys):
    answer(monkeypatch, "Old thing", "", "2001-01-01", f"{NEXT_YEAR}-01-01", "", "")
    assert main(["add", str(life)]) == 0
    assert "2001-01-01 has already passed" in capsys.readouterr().err


def test_end_of_input_adds_nothing(life: Path, monkeypatch, capsys):
    answer(monkeypatch, "Clean gutters")
    assert main(["add", str(life)]) == 1
    assert "Nothing was added." in capsys.readouterr().err
    assert life.read_text() == LIFE


def test_flags_skip_the_questions(life: Path, monkeypatch):
    answer(monkeypatch)
    assert main(["add", str(life), "--name", "Car registration", "--due", f"{NEXT_YEAR}-08-31"]) == 0
    assert main(["add", str(life), "--name", "Descale kettle", "--every", "quarterly"]) == 0
    tasks = load(life).tasks
    assert (tasks[-2].name, tasks[-2].start) == ("Car registration", D(NEXT_YEAR, 8, 31))
    assert (tasks[-1].every, tasks[-1].start) == (Interval(3, "month"), D.today())


@pytest.mark.parametrize(
    "flags, message",
    [
        (["--name", "X"], "Give --every"),
        (["--name", "X", "--every", "monthly", "--due", "2099-01-01"], "not both"),
        (["--name", "X", "--start", "2099-01-01", "--due", "2099-01-01"], "only applies"),
        (["--name", "X", "--every", "now and then"], "is not an interval"),
        (["--name", "X", "--due", "2001-01-01"], "has already passed"),
        (["--name", " Flush water heater ", "--every", "monthly"], "already a task"),
    ],
)
def test_bad_flags(life: Path, capsys, flags, message):
    assert main(["add", str(life), *flags]) == 2
    assert message in capsys.readouterr().err
    assert life.read_text() == LIFE


def test_quotes_names_yaml_would_misread(life: Path):
    for name in ("Renew: car registration", "#1 priority", "yes", "2027-01-01"):
        assert main(["add", str(life), "--name", name, "--every", "yearly", "--notes", "a: b"]) == 0
    tasks = load(life).tasks
    assert [t.name for t in tasks[-4:]] == ["Renew: car registration", "#1 priority", "yes", "2027-01-01"]
    assert {t.notes for t in tasks[-4:]} == {"a: b"}


def test_creates_the_file(tmp_path: Path):
    life = tmp_path / "life.yml"
    assert main(["add", str(life), "--name", "Water plants", "--every", "weekly"]) == 0
    assert life.read_text().startswith("tasks:\n  - name: Water plants\n    every: weekly\n")
    assert main(["check", str(life)]) == 0


def test_matches_the_file_layout(tmp_path: Path):
    life = tmp_path / "life.yml"
    life.write_bytes(b"tasks:\r\n- name: Filter\r\n  every: monthly\r\n  start: 2026-01-01")
    assert main(["add", str(life), "--name", "Alarms", "--every", "6 months", "--start", "2026-02-01"]) == 0
    assert life.read_bytes() == (
        b"tasks:\r\n- name: Filter\r\n  every: monthly\r\n  start: 2026-01-01\r\n"
        b"- name: Alarms\r\n  every: 6 months\r\n  start: 2026-02-01"
    )


def test_after_inline_and_block_scalar_tasks(tmp_path: Path):
    life = tmp_path / "life.yml"
    life.write_text(
        "tasks:\n"
        "  - name: Filter\n    every: monthly\n    start: 2026-01-01\n    notes: |\n      Hall closet\n"
        "  - {name: Alarms, every: 6 months, start: 2026-02-01}\n"
    )
    assert main(["add", str(life), "--name", "Gutters", "--every", "yearly"]) == 0
    assert life.read_text().endswith(
        "start: 2026-02-01}\n  - name: Gutters\n    every: yearly\n"
        + (f"    start: {D.today().isoformat()}\n")
    )
    life.write_text(
        "tasks:\n  - name: Filter\n    every: monthly\n    start: 2026-01-01\n    notes: |\n      Hall\n"
    )
    assert main(["add", str(life), "--name", "Gutters", "--every", "yearly"]) == 0
    assert "      Hall\n  - name: Gutters\n" in life.read_text()
    assert load(life).tasks[0].notes == "Hall"


def test_leaves_inline_task_lists_alone(tmp_path: Path, capsys):
    life = tmp_path / "life.yml"
    life.write_text("tasks: [{name: Filter, every: monthly, start: 2026-01-01}]\n")
    assert main(["add", str(life), "--name", "Gutters", "--every", "yearly"]) == 1
    assert "nothing was changed" in capsys.readouterr().err
    assert life.read_text() == "tasks: [{name: Filter, every: monthly, start: 2026-01-01}]\n"
