"""Command-line interface: lifecal init | build | upcoming | add | done | check."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from importlib import resources
from pathlib import Path

import yaml

from . import __version__, edit, ics, model, schedule

DEFAULT_FILE = "life.yml"


def template_names() -> list[str]:
    folder = resources.files("lifecal") / "templates"
    return sorted(p.name.removesuffix(".yml") for p in folder.iterdir() if p.name.endswith(".yml"))


def read_template(name: str) -> str:
    return (resources.files("lifecal") / "templates" / f"{name}.yml").read_text(encoding="utf-8")


def _date(value: str) -> dt.date:
    try:
        return model.parse_date(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _load(paths: list[str], name: str | None = None) -> model.Calendar:
    loaded, problems = [], []
    for path in paths:
        try:
            loaded.append((path, model.load(path)))
        except model.ConfigError as exc:
            problems += exc.problems if len(paths) == 1 else [f"{path}: {p}" for p in exc.problems]
    if problems:
        raise model.ConfigError(problems)
    cal = model.combine(loaded, name)
    for warning in cal.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return cal


def cmd_init(args: argparse.Namespace) -> int:
    if args.list:
        print("\n".join(template_names()))
        return 0
    if args.template not in template_names():
        choices = ", ".join(template_names())
        print(f"Unknown template '{args.template}'. Choose from: {choices}", file=sys.stderr)
        return 2
    out = Path(args.output)
    if out.exists() and not args.force:
        print(f"{out} already exists. Use --force to replace it.", file=sys.stderr)
        return 1
    out.write_text(read_template(args.template), encoding="utf-8")
    print(f"Created {out} from the '{args.template}' template.")
    print(f"Edit the dates, then run: lifecal build {out}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    cal = _load(args.files, args.name)
    if args.output:
        out = Path(args.output)
    elif len(args.files) == 1:
        out = Path(args.files[0]).with_suffix(".ics")
    else:
        out = Path(DEFAULT_FILE).with_suffix(".ics")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(ics.render(cal).encode("utf-8"))
    print(f"Wrote {len(cal.tasks)} task(s) to {out}")
    return 0


def cmd_upcoming(args: argparse.Namespace) -> int:
    cal = _load(args.files)
    today = dt.date.today()
    rows = schedule.upcoming(cal.tasks, today, args.days)
    if args.format == "json":
        items = [
            {
                "date": day.isoformat(),
                "days_left": (day - today).days,
                "task": task.name,
                "every": str(task.every) if task.every else None,
                "notes": task.notes,
            }
            for day, task in rows
        ]
        print(json.dumps(items, indent=2))
        return 0
    if not rows:
        print(f"Nothing due in the next {args.days} days.")
        return 0
    for day, task in rows:
        left = (day - today).days
        when = "today" if left == 0 else f"in {left} day{'' if left == 1 else 's'}"
        print(f"{day.isoformat()}  {when:<13}  {task.name}")
    return 0


class Cancelled(Exception):
    pass


def ask(question: str, check, default: str = ""):
    """Ask until `check` accepts the answer. An empty answer means `default`."""
    while True:
        try:
            shown = f" [{default}]" if default else ""
            answer = input(f"{question}{shown}: ").strip() or default
        except EOFError:
            print(file=sys.stderr)
            raise Cancelled from None
        try:
            return check(answer)
        except ValueError as exc:
            print(f"  {exc}", file=sys.stderr)


def _new_name(cal: model.Calendar | None):
    taken = {task.name.lower() for task in cal.tasks} if cal else set()

    def check(value: str) -> str:
        if not value:
            raise ValueError("Give the task a name.")
        if value.lower() in taken:
            raise ValueError(f"There is already a task called '{value}'.")
        return value

    return check


def _interval(value: str) -> str:
    if value:
        model.parse_interval(value)
    return value


def _remind(value: str) -> str:
    if value:
        model.parse_remind(value)
    return value


def _future(value: str) -> dt.date:
    day = model.parse_date(value)
    if day < dt.date.today():
        raise ValueError(f"{day.isoformat()} has already passed.")
    return day


def cmd_add(args: argparse.Namespace) -> int:
    path = Path(args.file)
    cal = model.load(path) if path.exists() else None
    if args.every and args.due:
        print("Give either --every (repeating) or --due (one date), not both.", file=sys.stderr)
        return 2
    if args.start and args.due:
        print("--start only applies to repeating tasks. Use --every with it.", file=sys.stderr)
        return 2
    name = args.name.strip() if args.name is not None else None
    every, start, due, remind, notes = args.every, args.start, args.due, args.remind, args.notes
    checks = [(_new_name(cal), name), (_interval, every), (_remind, remind)]
    if due:
        checks.append((_future, due.isoformat()))
    for check, value in checks:
        if value is None:
            continue
        try:
            check(value)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2

    if name is not None and not every and not due:
        print("Give --every with a repeat interval, or --due with a date.", file=sys.stderr)
        return 2
    if name is None:
        try:
            name = ask("Task name", _new_name(cal))
            if not every and not due:
                every = ask(
                    'Repeats every (like "3 months" or "yearly"; empty for a one-off date)', _interval
                )
            if every and not start:
                start = ask("First date", model.parse_date, dt.date.today().isoformat())
            if not every and not due:
                due = ask("Date (YYYY-MM-DD)", _future)
            if remind is None:
                remind = ask('Reminder (like "2 weeks before" or "none"; empty for the default)', _remind)
            if notes is None:
                notes = ask("Notes (optional)", str)
        except Cancelled:
            print("Nothing was added.", file=sys.stderr)
            return 1

    fields: list[tuple[str, str | dt.date]] = [("name", name)]
    if every:
        fields += [("every", every), ("start", start or dt.date.today())]
    else:
        fields.append(("due", due))
    if remind:
        fields.append(("remind", remind))
    if notes:
        fields.append(("notes", notes.strip()))

    if cal is None:
        text = "tasks:\n" + edit.task_block(fields)
        task = model.parse(yaml.safe_load(text), source=str(path)).tasks[0]
    else:
        # Bytes keep the file's own line endings.
        text, task = edit.add_task(path.read_bytes().decode("utf-8"), cal, fields)
    path.write_bytes(text.encode("utf-8"))

    when = (
        f"every {task.every} from {task.start.isoformat()}"
        if task.repeats
        else f"due {task.start.isoformat()}"
    )
    print(f"Added '{task.name}' to {path}, {when}.")
    print("Run lifecal build to update your calendar.")
    return 0


def cmd_done(args: argparse.Namespace) -> int:
    path = Path(args.file)
    cal = model.load(path)
    index = edit.find_task(cal, args.task)
    task = cal.tasks[index]
    today = dt.date.today()
    done = args.on or today
    if done > today:
        print(f"{done.isoformat()} is in the future. Use --on with the day you did it.", file=sys.stderr)
        return 2
    if not args.next and not task.repeats:
        print(
            f"'{task.name}' only happens once. Give its new date with --next YYYY-MM-DD, "
            f"or remove it from {path}.",
            file=sys.stderr,
        )
        return 1
    upcoming = args.next or edit.next_date(task, done)
    if upcoming <= done:
        print(f"--next must be later than {done.isoformat()}.", file=sys.stderr)
        return 2
    if task.until and upcoming > task.until:
        print(
            f"'{task.name}' ends on {task.until.isoformat()}, before its next date "
            f"({upcoming.isoformat()}). Remove it from {path}, or change 'until'.",
            file=sys.stderr,
        )
        return 1
    # Bytes keep the file's own line endings.
    text = path.read_bytes().decode("utf-8")
    path.write_bytes(edit.mark_done(text, cal, index, done, upcoming).encode("utf-8"))
    print(f"{task.name}: done {done.isoformat()}, next due {upcoming.isoformat()}")
    print("Run lifecal build to update your calendar.")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    cal = _load(args.files)
    repeating = sum(task.repeats for task in cal.tasks)
    print(f"{', '.join(args.files)} looks good: {len(cal.tasks)} task(s), {repeating} repeating.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lifecal",
        description="Turn a plain-text list of life and home chores into a calendar you can subscribe to.",
    )
    parser.add_argument("--version", action="version", version=f"lifecal {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="command")

    p = sub.add_parser("init", help="start a task file from a template")
    p.add_argument("template", nargs="?", default="starter", help="template name (default: starter)")
    p.add_argument("-o", "--output", default=DEFAULT_FILE, help=f"file to create (default: {DEFAULT_FILE})")
    p.add_argument("--list", action="store_true", help="show available templates")
    p.add_argument("--force", action="store_true", help="overwrite an existing file")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("build", help="write an .ics calendar file from one or more task files")
    p.add_argument(
        "files",
        nargs="*",
        default=[DEFAULT_FILE],
        metavar="file",
        help=f"task files (default: {DEFAULT_FILE})",
    )
    p.add_argument("-o", "--output", help="where to write (default: same name, .ics)")
    p.add_argument("--name", help="calendar name (default: the name set in the task files)")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("upcoming", help="list what is due soon")
    p.add_argument(
        "files",
        nargs="*",
        default=[DEFAULT_FILE],
        metavar="file",
        help=f"task files (default: {DEFAULT_FILE})",
    )
    p.add_argument("--days", type=int, default=90, help="how far ahead to look (default: 90)")
    p.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    p.set_defaults(func=cmd_upcoming)

    p = sub.add_parser("add", help="add a task by answering a few questions")
    p.add_argument("file", nargs="?", default=DEFAULT_FILE, help=f"task file (default: {DEFAULT_FILE})")
    p.add_argument("--name", help="task name; with it, nothing is asked")
    p.add_argument("--every", metavar="INTERVAL", help='repeat interval, like "3 months" or yearly')
    p.add_argument(
        "--start", type=_date, metavar="DATE", help="first date of a repeating task (default: today)"
    )
    p.add_argument("--due", type=_date, metavar="DATE", help="date of a one-off task")
    p.add_argument("--remind", help='like "2 weeks before" or none (default: the file\'s default)')
    p.add_argument("--notes", help="details shown in the event")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("done", help="record that you did a task and move its next date forward")
    p.add_argument("task", help="task name, or any part of it that matches only one task")
    p.add_argument("file", nargs="?", default=DEFAULT_FILE, help=f"task file (default: {DEFAULT_FILE})")
    p.add_argument("--on", type=_date, metavar="DATE", help="day you did it (default: today)")
    p.add_argument("--next", type=_date, metavar="DATE", help="next date (default: one interval after)")
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("check", help="validate a task file")
    p.add_argument(
        "files",
        nargs="*",
        default=[DEFAULT_FILE],
        metavar="file",
        help=f"task files (default: {DEFAULT_FILE})",
    )
    p.set_defaults(func=cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except model.ConfigError as exc:
        print("Could not read the task file:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
