"""Change dates inside a task file without touching its comments or layout."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import yaml

from . import schedule
from .model import Calendar, ConfigError, Task, parse

BY_HAND = "could not update the dates safely, so nothing was changed. Edit the file by hand instead."


def find_task(cal: Calendar, wanted: str) -> int:
    """Return the index of the task called `wanted`, or the only one whose name contains it."""
    key = wanted.strip().lower()
    names = [task.name.lower() for task in cal.tasks]
    matches = [i for i, name in enumerate(names) if name == key]
    if not matches and key:
        matches = [i for i, name in enumerate(names) if key in name]
    if not matches:
        raise ConfigError([f"no task matches '{wanted}'"])
    if len(matches) > 1:
        found = ", ".join(f"'{cal.tasks[i].name}'" for i in matches)
        raise ConfigError([f"'{wanted}' matches more than one task: {found}"])
    return matches[0]


def next_date(task: Task, done: dt.date) -> dt.date:
    """One interval after `done`, kept off dates that calendar apps skip in some months or years."""
    day = schedule.nth_occurrence(done, task.every, 1)
    if task.every.unit == "month" and day.day > 28:
        return day.replace(day=28)
    if task.every.unit == "year" and (day.month, day.day) == (2, 29):
        return day.replace(day=28)
    return day


def mark_done(text: str, cal: Calendar, index: int, done: dt.date, upcoming: dt.date) -> str:
    """Return `text` with the task's date moved to `upcoming` and `last_done` set."""
    task = cal.tasks[index]
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    tasks = next(value for key, value in root.value if key.value == "tasks")
    node = tasks.value[index]
    fields = {key.value: (key, value) for key, value in node.value}
    date_field = "start" if task.repeats else "due"
    if date_field not in fields:  # it came from a YAML merge key
        raise ConfigError([f"{task.name}: {BY_HAND}"])

    key, value = fields[date_field]
    edits = [(value.start_mark.index, value.end_mark.index, upcoming.isoformat())]
    if "last_done" in fields:
        old = fields["last_done"][1]
        edits.append((old.start_mark.index, old.end_mark.index, done.isoformat()))
    elif node.flow_style:
        edits.append((value.end_mark.index, value.end_mark.index, f", last_done: {done.isoformat()}"))
    else:
        eol = "\r\n" if "\r\n" in text else "\n"
        line_end = text.find("\n", value.end_mark.index)
        line = f"{' ' * key.start_mark.column}last_done: {done.isoformat()}"
        if line_end == -1:
            edits.append((len(text), len(text), eol + line))
        else:
            edits.append((line_end + 1, line_end + 1, line + eol))

    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]

    # Anchors and other unusual YAML can make one edit reach several tasks.
    expected = list(cal.tasks)
    expected[index] = replace(task, start=upcoming, last_done=done)
    try:
        changed = parse(yaml.safe_load(text))
    except (yaml.YAMLError, ConfigError):
        raise ConfigError([f"{task.name}: {BY_HAND}"]) from None
    if changed.tasks != tuple(expected):
        raise ConfigError([f"{task.name}: {BY_HAND}"])
    return text
