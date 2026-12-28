# 0007. Hotkeys and overlay interaction

* Status: Accepted
* Date: 2026-12-16

## Context
The previous defaults were the single keys `` ` ``, `1` and `.`, registered globally. Those
keys are normal typing, so the program reacted whenever they were pressed in any application.

Research (Overwolf's product guidelines for in-game overlays, Discord's overlay design notes,
and overlay-tool documentation) converges on a few conventions:
* Offer a default hotkey but let users change it, and warn about conflicts with other apps.
* Remind users of the hotkeys in the interface.
* Overlays that sit above a game should be able to be click-through, because clicking an
  overlay moves keyboard focus away from the game and some games then hide the cursor.
* Provide a toggle to show or hide the overlay rather than closing it.

## Decision
* Defaults are modifier combinations: `ctrl+alt+r` scan, `ctrl+alt+h` show/hide,
  `ctrl+alt+q` quit. All are configurable; two actions may not share a combination; a
  single-key binding logs a warning explaining the typing problem.
* The overlay is a borderless, always-on-top, semi-transparent window that is click-through,
  so it never takes focus or intercepts clicks meant for the game.
* The overlay shows a one-line hotkey reminder when it appears.
* An opt-in `auto_scan` mode (off by default) removes the need for a scan hotkey by watching
  for the recruitment screen at a low rate.

## Consequences
* No more global key collisions during normal typing.
* A click-through overlay cannot be dragged or clicked; position is set by `corner` in the
  settings, which is enough for a short read-only list.
* The overlay can only appear over windowed or borderless games, not exclusive fullscreen.

## Alternatives considered
* Keep single keys: simplest, but collides with typing everywhere.
* Interactive (clickable) overlay: needs focus handling and exclusive-input modes that add
  complexity for a read-only list.
