# 0005. Package layout, Python version and TOML configuration

* Status: Accepted
* Date: 2026-12-16

## Context
The project was flat modules configured by editing `const.py`, which required rebuilding the
executable to change a hotkey, and which mixed configuration with runtime state (a global
`BytesIO` buffer).

## Decision
* `src/arknights_recruit/` package with a `pyproject.toml`, a console script `ark-recruit`,
  and `python -m arknights_recruit`.
* Python 3.11 or newer, so the standard library provides `tomllib`.
* User settings live in a TOML file (`%APPDATA%\ark-recruit\config.toml` on Windows),
  validated at start-up; unknown keys warn, invalid values stop with a clear message.
  `ark-recruit config init` writes a commented file.
* Pure logic (data, solver, rows, config) has no Windows or OpenCV dependency, so it is tested
  on any platform. Windows-only code (window capture, hotkeys, overlay) is isolated behind the
  small interfaces in `app.py`.
* Type hints throughout; `mypy --strict` on everything except the Windows UI shims; `ruff`.

## Consequences
* Changing settings no longer needs a rebuild.
* Easy to test and to run in CI on Linux.
* Python 3.10 and older are not supported.

## Alternatives considered
* Keep `const.py`: simplest, but rebuild-to-configure is the main usability complaint.
* INI/JSON/YAML: INI lacks types, JSON has no comments, YAML needs a dependency.
