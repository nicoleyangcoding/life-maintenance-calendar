"""Change dates inside a task file without touching its comments or layout."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import yaml

from . import schedule
from .model import Calendar, ConfigError, Task, parse

BY_HAND = "could not update the dates safely, so nothing was changed. Edit the file by hand instead."
NOT_ADDED = "could not add it safely, so nothing was changed. Add it to the file by hand instead."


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


def scalar(value: str | dt.date) -> str:
    """`value` written so YAML reads it back unchanged."""
    if isinstance(value, dt.date):
        return value.isoformat()
    return yaml.safe_dump(value, allow_unicode=True, width=1_000_000).removesuffix("\n...\n").strip()


def task_block(
    fields: list[tuple[str, str | dt.date]], dash: int = 2, indent: int = 4, eol: str = "\n"
) -> str:
    lines = [f"{' ' * dash}- {fields[0][0]}: {scalar(fields[0][1])}"]
    lines += [f"{' ' * indent}{key}: {scalar(value)}" for key, value in fields[1:]]
    return eol.join(lines) + eol


def add_task(text: str, cal: Calendar, fields: list[tuple[str, str | dt.date]]) -> tuple[str, Task]:
    """Append a task to the `tasks:` list in `text`. `fields` are (key, value) pairs, name first."""
    name = fields[0][1]
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    tasks = next(value for key, value in root.value if key.value == "tasks")
    if tasks.flow_style:
        raise ConfigError([f"{name}: {NOT_ADDED}"])

    item = tasks.value[-1]
    line_start = text.rfind("\n", 0, item.start_mark.index) + 1
    before = text[line_start : item.start_mark.index]
    dash = before.rfind("-")
    if dash == -1 or before[:dash].strip():
        raise ConfigError([f"{name}: {NOT_ADDED}"])
    indent = dash + 2 if item.flow_style else item.start_mark.column
    end = item.end_mark.index if item.flow_style else item.value[-1][1].end_mark.index

    eol = "\r\n" if "\r\n" in text else "\n"
    block = task_block(fields, dash, indent, eol)

    if end > 0 and text[end - 1] == "\n":  # a block scalar ends after its own line break
        text = text[:end] + block + text[end:]
    else:
        line_end = text.find("\n", end)
        if line_end == -1:
            text = text + eol + block.removesuffix(eol)
        else:
            text = text[: line_end + 1] + block + text[line_end + 1 :]

    try:
        changed = parse(yaml.safe_load(text))
    except (yaml.YAMLError, ConfigError):
        raise ConfigError([f"{name}: {NOT_ADDED}"]) from None
    if changed.tasks[:-1] != cal.tasks or len(changed.tasks) != len(cal.tasks) + 1:
        raise ConfigError([f"{name}: {NOT_ADDED}"])
    if changed.tasks[-1].name != name:
        raise ConfigError([f"{name}: {NOT_ADDED}"])
    return text, changed.tasks[-1]
