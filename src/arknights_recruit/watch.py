"""Watch mode: notice that the recruitment screen changed, without reading it every time.

Reading the screen costs about 50 ms (capture, find the buttons, OCR). Doing that several times
a second just to see whether anything happened would keep a CPU core busy for nothing. So watch
mode looks first at a cheap *signature* of a thin strip of the window, the part that holds the
tag buttons, and runs the full read only when the strip has changed and then stopped moving.

Idle cost is one small capture (about 7 ms) plus a 0.4 ms comparison per check, a few percent of
one core. Everything here is pure (the caller passes in the time), so it is tested without a
screen or a clock. See docs/PERFORMANCE.md for the measurements behind the numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

# The strip of the window that holds the tag buttons, as fractions of the window height, the
# strip being centred horizontally: top, height, and width (all times the height).
STRIP_TOP, STRIP_HEIGHT, STRIP_WIDTH = 0.46, 0.24, 1.0

SIGNATURE_GRID = (192, 48)  # the strip is reduced to this many blocks
BLOCK_LEVEL = 50  # a block counts as changed when its grey level moves by more than this
# Fraction of blocks that must change for the strip to count as changed. Measured on real scans:
# dust and a still cursor move at most about 0.5% of blocks while swapping the tags moves at
# least about 0.7%, so this sits below both and a spurious read only costs one cheap re-read.
CHANGE_THRESHOLD = 0.003

IDLE_TICK = 0.25  # seconds between checks while a recruitment screen is showing
SETTLE_TICK = 0.05  # between checks while the strip is still changing (find the stop quickly)
OFFSCREEN_TICK = 0.15  # between checks while no recruitment screen is showing: this is the
# delay before a reopened screen is even noticed, so it is short (one strip capture each, ~7 ms)
EAGER_GAP = 0.25  # while no recruitment screen is up, try a read this often during movement
MIN_READ_GAP = 0.15  # never run two full reads closer together than this
MAX_SETTLE = 1.5  # read anyway if the strip is still moving after this long (animated screen)
HEARTBEAT = 5.0  # re-read this often on a recruitment screen, in case a small change was missed
BLOCKED_HEARTBEAT = 1.0  # while the mouse covers a tag: keep looking until it is moved away
MAX_ATTEMPTS = 3  # reads of the same screen when the result is unsure (dust, cursor)


def strip_box(width: int, height: int) -> tuple[int, int, int, int]:
    """(left, top, width, height) of the watched strip inside a `width` x `height` window."""
    strip_w = min(int(STRIP_WIDTH * height), width)
    left = max((width - strip_w) // 2, 0)
    return left, int(STRIP_TOP * height), strip_w, max(int(STRIP_HEIGHT * height), 1)


def signature(strip_bgr: Any) -> Any:
    """A small grey picture of the strip, for cheap before/after comparison."""
    gray = cv2.cvtColor(strip_bgr, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, SIGNATURE_GRID, interpolation=cv2.INTER_AREA).astype(np.int16)


def changed_fraction(a: Any, b: Any) -> float:
    """Share of blocks whose grey level differs noticeably between two signatures."""
    return float((np.abs(a - b) > BLOCK_LEVEL).mean())


@dataclass(frozen=True, slots=True)
class Step:
    """What the watcher wants next: whether to do a full read now, and how long to sleep."""

    read: bool
    delay: float


class ChangeWatcher:
    """Decides, from successive strip signatures, when a full read is worth doing."""

    def __init__(self, idle_tick: float = IDLE_TICK) -> None:
        self.idle_tick = idle_tick
        self._clear()

    def _clear(self) -> None:
        self._previous: Any = None  # signature at the previous check
        self._last_read: Any = None  # signature when we last read the screen
        self._last_read_at = float("-inf")
        self._moving_since: float | None = None
        self._pending = False  # the strip changed since the last read
        self._on_screen = False  # the last read found a recruitment screen
        self._blocked = False  # the mouse cursor covers a tag, so the read cannot succeed yet
        self._attempts = 0
        self._wants_retry = False

    def reset(self) -> None:
        """Forget everything, so the next check reads the screen again."""
        self._clear()

    def observe(self, sig: Any, now: float) -> Step:
        """Feed the current signature; get back whether to read and how long to wait."""
        # The very first look is a baseline, not a movement: read it straight away.
        moved = (
            self._previous is not None and changed_fraction(sig, self._previous) > CHANGE_THRESHOLD
        )
        self._previous = sig
        if moved:
            self._pending = True
            if self._moving_since is None:
                self._moving_since = now
            if now - self._moving_since < MAX_SETTLE:
                # Still moving. If nothing is on screen the thing moving may be the recruitment
                # screen fading in, so try a read now and then instead of waiting for stillness;
                # a failed look costs only a capture. Otherwise wait for it to stop.
                if not self._on_screen and now - self._last_read_at >= EAGER_GAP:
                    self._last_read, self._last_read_at = sig, now
                    self._pending, self._wants_retry = False, False
                    return Step(True, SETTLE_TICK)
                return Step(False, SETTLE_TICK)
        else:
            self._moving_since = None

        due = self._last_read is None or self._wants_retry
        if not due and self._pending:
            due = changed_fraction(sig, self._last_read) > CHANGE_THRESHOLD
            if due:
                self._attempts = 0  # a new screen, so the retry allowance starts again
            else:
                self._pending = False  # it moved but ended up looking the same
        beat = BLOCKED_HEARTBEAT if self._blocked else HEARTBEAT
        if not due and self._on_screen and now - self._last_read_at >= beat:
            due = True
        if not due:
            return Step(False, self._tick())
        if now - self._last_read_at < MIN_READ_GAP:
            return Step(False, SETTLE_TICK)
        self._last_read, self._last_read_at = sig, now
        self._pending, self._moving_since = False, None
        return Step(True, self._tick())

    def read_finished(self, outcome: str) -> None:
        """Tell the watcher how the read went: shown, same, unsure, blocked, hidden, none, busy.

        "blocked" means the mouse cursor covers a tag. Moving the mouse changes the watched strip
        (the game draws its own cursor there), which triggers a read at once; the shorter
        heartbeat is a safety net that keeps looking even if that were missed.
        """
        if outcome == "busy":  # a manual scan held the lock; try again at the next check
            self._last_read, self._last_read_at = None, float("-inf")
            return
        self._on_screen = outcome in {"shown", "same", "unsure", "blocked"}
        self._blocked = outcome == "blocked"
        if outcome == "unsure":
            self._attempts += 1
            self._wants_retry = self._attempts < MAX_ATTEMPTS
        else:
            self._attempts = 0
            self._wants_retry = False

    def _tick(self) -> float:
        if self._pending or self._wants_retry:
            return SETTLE_TICK
        return self.idle_tick if self._on_screen else OFFSCREEN_TICK
