# 0008. Windows capture and overlay implementation

* Status: Accepted
* Date: 2026-12-16

## Context
Arknights now has an official Windows client (global release 13 August 2026), so the tool no
longer has to find an emulator window with a title-bar offset (`IS_BLUESTACKS`,
`BLUESTACKS_TOP`) and hard-coded window sizes. The old code grabbed the window with PIL
and kept the screenshot in a module-level buffer.

The overlay must (a) sit on top of the game, (b) not steal clicks or keyboard focus,
(c) not appear in the screenshots the tool takes of the game, and (d) stay small to package.

## Decision
* **Window lookup:** find the largest visible, non-minimised top-level window whose title
  matches a configurable regular expression; use its *client* rectangle (no borders).
* **Capture:** grab that rectangle from the desktop with `mss`, returning a BGR array. This
  works for DirectX games in windowed or borderless mode. The process is made per-monitor
  DPI aware first so window rectangles and capture pixels agree.
* **Overlay:** Tkinter (standard library, no extra download) with a borderless, topmost,
  semi-transparent window. Win32 extended styles make it click-through and non-activating
  (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`), and
  `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` keeps it out of our own screenshots.
* **Isolation:** all Win32 calls go through `ctypes` in one module (`winapi.py`), without
  `pywin32`. Decisions about content and placement are pure functions (`rows.py`,
  `geometry.py`) that are unit-tested; the Tk file only draws.

## Consequences
* Smaller executable and fewer dependencies than Qt or pywin32.
* Capture sees whatever is on screen over the game, and cannot capture exclusive-fullscreen
  or minimised windows. The README says to use windowed or borderless mode.
* Excluding the overlay from capture needs Windows 10 version 2004 or newer; older systems log
  a warning, and then the overlay could appear in scans (detection should tolerate this).
* The Tk and Win32 layers cannot be exercised on the Linux CI runners; they are covered by the
  Windows smoke test and by manual testing.

## Alternatives considered
* PySide6/Qt: nicer anti-aliasing and per-pixel alpha, but adds tens of megabytes for a text list.
* Windows Graphics Capture: captures a specific window even when covered, but needs extra
  dependencies and a newer Windows API surface; revisit if covered-window capture matters.
* `PrintWindow`/`BitBlt` of the window: returns black frames for many DirectX games.
