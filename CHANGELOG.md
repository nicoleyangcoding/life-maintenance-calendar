# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [0.8.0] - 2026-12-23

### Added
- `lifecal add` adds a task by asking for its name, repeat interval, date, reminder and notes, and checks each answer as you go. The task is appended to the file without touching its comments or layout, and the file is created if it doesn't exist. Pass `--name` (with `--every` or `--due`) to add one without any questions.

## [0.7.0] - 2026-12-19

### Added
- `remind_at` sets the time of day a reminder goes off, like `"09:00"` or `6pm`. Put it under `calendar:` for every task, or on a single task. Calendars without it are unchanged.

## [0.6.0] - 2026-12-14

### Added
- `lifecal done "<task>"` records when you did a task and moves its next date forward, editing the task file in place and keeping comments and layout. `--on` sets the day you did it and `--next` picks the next date.
- Optional `last_done` field on tasks, shown in the calendar event.

## [0.5.0] - 2026-12-08

### Added
- Template: `new-baby` (well-child visits through age 2.5 then yearly checkups, dental checkups, car seat fit checks and expiry, childproofing walk-throughs).

## [0.4.0] - 2026-12-04

### Added
- Templates: `bike` (chain, tires, brakes, tune-up, helmet), `garden` (fertilizing, mower service, seed starting, outdoor taps) and `small-business` (estimated taxes, annual report, license, insurance and domain renewals).

## [0.3.0] - 2026-11-19

### Added
- `build`, `upcoming` and `check` accept several task files and combine them, like `lifecal build home.yml car.yml`. Each file keeps its own reminder default, problems and warnings name the file they come from, and a task that appears in two files gets a warning.
- `lifecal build --name` sets the calendar name. When combined files have different names, the calendar is called "Life maintenance" unless you pass `--name`.

## [0.2.1] - 2026-11-15

### Fixed
- One-off tasks whose `due` date has already passed now print a warning from `check`, `build` and `upcoming`, instead of silently disappearing from the upcoming list.

## [0.2.0] - 2026-11-05

### Added
- `lifecal upcoming --format json` prints the upcoming list as JSON (date, days left, task, repeat interval, notes)

## [0.1.0] - 2026-10-29

### Added
- `lifecal init`, `build`, `upcoming` and `check` commands
- Repeating tasks (`every` + `start`, optional `until`) and one-off tasks (`due`)
- Per-task and default reminders
- Templates: starter, homeowner, renter, car-owner, pet-owner, travel-docs
- GitHub Action for building the calendar in CI and publishing to GitHub Pages
