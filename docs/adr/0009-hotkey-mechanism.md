# 0009. Hotkey mechanism: RegisterHotKey instead of a keyboard hook

* Status: Accepted
* Date: 2026-12-16

## Context
The old tool used the `keyboard` package, which installs a low-level hook that sees every
keystroke system-wide. That is more access than the tool needs, can be flagged by security
software, does not tell you when another program already uses a key, and is rarely updated.
Decision 0007 fixed *which* keys to use (modifier combinations); this decides *how*.

## Decision
Use the Windows `RegisterHotKey` API on a dedicated thread with a message loop:
* Needs no administrator rights and sees only the registered combinations.
* Registration fails if another program already owns the combination, so conflicts are
  reported on the overlay and in the log instead of failing silently.
* `MOD_NOREPEAT` prevents repeated triggers while a key is held.
* Combinations are parsed by a pure function (`parse_hotkey`) that is validated when the
  config loads, so a typo is reported at start-up with the offending text.

## Consequences
* One fewer third-party dependency; no keystroke monitoring.
* Hotkeys do not work while a *higher-privilege* window (for example a game started as
  administrator) has focus, which is a general limit of the API; the log explains conflicts.
* Only key combinations (not mouse buttons or hold-to-show) are supported.

## Alternatives considered
* Keep `keyboard`: more capable (hold-to-show, suppression) but broader access for no needed gain.
* `pynput`: similar hook-based trade-offs.
