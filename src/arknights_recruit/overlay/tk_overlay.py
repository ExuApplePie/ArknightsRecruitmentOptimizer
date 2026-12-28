"""A small click-through, always-on-top overlay drawn with Tkinter.

Everything that decides *what* to show lives in ``rows.py`` and ``geometry.py`` (both tested);
this file only draws it.
"""

from __future__ import annotations

import _tkinter
import gc
import logging
import queue
import time
import tkinter as tk
from collections.abc import Callable

from .. import winapi
from ..config import HotkeyConfig, OverlayConfig
from ..geometry import Rect, place_overlay
from ..models import OverlayRow

log = logging.getLogger(__name__)

BACKGROUND = "#14161a"
HEADING = "#f2f4f7"
DETAIL = "#aab2bf"
KIND_COLOURS = {
    "star-6": "#ff9d3c",
    "star-5": "#ffd24a",
    "star-4": "#c28cff",
    "robot": "#6fd0ff",
    "info": "#9aa4b2",
    "warning": "#ff6b6b",
    "seen": "#7d8799",
}
# Rows whose *guaranteed* minimum is 5 or 6 stars stand out as a tinted card with an accent bar.
HIGHLIGHT_BACKGROUND = {"star-6": "#3b2411", "star-5": "#38310f"}
BADGES = {"star-6": "GUARANTEED 6★", "star-5": "GUARANTEED 5★"}
FONT = "Segoe UI"
PUMP_SECONDS = 0.008  # how often queued overlay updates are drawn; this bounds the show latency
MAX_EVENTS = 200


def build_row_widgets(parent: tk.Misc, rows: list[OverlayRow], size: int) -> None:
    """Draw `rows` into `parent` (shared by the overlay and the visual check in the tests)."""
    for row in rows:
        colour = KIND_COLOURS.get(row.kind, HEADING)
        if row.kind == "seen":  # a small, quiet line rather than a headed row
            tk.Label(
                parent, text=row.heading, fg=colour, bg=BACKGROUND, anchor="w",
                justify="left", font=(FONT, max(size - 3, 8)), wraplength=520,
            ).pack(fill="x", padx=12, pady=(8, 0))  # fmt: skip
            continue
        tint = HIGHLIGHT_BACKGROUND.get(row.kind)
        card = tk.Frame(parent, bg=tint or BACKGROUND)
        card.pack(
            fill="x",
            padx=(8 if tint else 0, 8 if tint else 0),
            pady=(8, 0) if not tint else (10, 2),
        )
        if tint:
            tk.Frame(card, bg=colour, width=6).pack(side="left", fill="y")
        body = tk.Frame(card, bg=tint or BACKGROUND)
        body.pack(side="left", fill="x", expand=True, padx=(6, 4) if tint else (12, 12))
        top = tk.Frame(body, bg=tint or BACKGROUND)
        top.pack(fill="x", pady=(4, 0) if tint else 0)
        tk.Label(
            top, text=row.heading, fg=colour, bg=tint or BACKGROUND, anchor="w",
            justify="left", font=(FONT, size, "bold"), wraplength=380 if tint else 520,
        ).pack(side="left")  # fmt: skip
        if row.kind in BADGES:
            tk.Label(
                top, text=BADGES[row.kind], fg="#14161a", bg=colour, padx=6,
                font=(FONT, max(size - 4, 8), "bold"),
            ).pack(side="right", padx=(8, 4))  # fmt: skip
        if row.detail:
            tk.Label(
                body, text=row.detail, fg=DETAIL if not tint else HEADING, bg=tint or BACKGROUND,
                anchor="w", justify="left", font=(FONT, size - 2), wraplength=520,
            ).pack(fill="x", pady=(0, 4) if tint else 0)  # fmt: skip


def _pretty(combo: str) -> str:
    return "+".join(part.capitalize() for part in combo.split("+"))


class TkOverlay:
    """Thread-safe: `show`, `hide`, `toggle` and `close` may be called from any thread."""

    def __init__(
        self,
        cfg: OverlayConfig,
        hotkeys: HotkeyConfig,
        locate_game: Callable[[], Rect | None],
        *,
        recordable: bool = False,
    ) -> None:
        self._cfg = cfg
        self._recordable = recordable
        self._hint = (
            f"{_pretty(hotkeys.toggle_watch)} watch on/off   {_pretty(hotkeys.scan)} scan once   "
            f"{_pretty(hotkeys.toggle_overlay)} hide   {_pretty(hotkeys.quit)} quit"
        )
        self._locate_game = locate_game
        self._jobs: queue.Queue[Callable[[], None]] = queue.Queue()
        self._root = tk.Tk()
        self._root.withdraw()
        self._root.overrideredirect(True)
        self._root.attributes("-topmost", True)
        self._root.attributes("-alpha", cfg.opacity)
        self._root.configure(bg=BACKGROUND)
        self._styled = False
        self._visible = False
        self._has_content = False
        self._hide_at: float | None = None
        self._closing = False

    # -- thread-safe API ------------------------------------------------------------------
    def show(self, rows: list[OverlayRow]) -> None:
        self._jobs.put(lambda: self._render(rows))

    def hide(self) -> None:
        self._jobs.put(self._hide)

    def toggle(self) -> None:
        self._jobs.put(self._toggle)

    def close(self) -> None:
        self._jobs.put(self._quit)

    def run(self) -> None:
        """Run the Tk loop on the calling thread until `close` is called.

        This is our own loop rather than `mainloop` with `after` timers: those timers stopped
        firing once a screen recording started, which froze the overlay on an old reading.
        """
        while not self._closing:
            self._tick()
            time.sleep(PUMP_SECONDS)
        self._root.destroy()
        # Tcl insists that its interpreter is deleted by the thread that made it. Other threads
        # (hotkeys, the watch loop) still hold this object, so drop the Tk references here, on
        # the Tk thread, and collect them now; otherwise the last reference can be released by
        # another thread at exit and Python prints "Tcl_AsyncDelete: async handler deleted by
        # the wrong thread".
        self._root = None  # type: ignore[assignment]
        while not self._jobs.empty():
            self._jobs.get_nowait()
        gc.collect()

    # -- Tk thread only -------------------------------------------------------------------
    def _tick(self) -> None:
        try:
            while not self._jobs.empty():
                self._jobs.get_nowait()()
            if self._hide_at is not None and time.monotonic() >= self._hide_at:
                self._hide_at = None
                self._hide()
            # Bounded, so a flood of window events cannot keep us from the next job.
            for _ in range(MAX_EVENTS):
                if not self._root.tk.dooneevent(_tkinter.DONT_WAIT):
                    break
        except Exception:
            log.exception("Overlay update failed")

    def _quit(self) -> None:
        self._closing = True

    def _clear(self) -> None:
        for child in self._root.winfo_children():
            child.destroy()

    def _render(self, rows: list[OverlayRow]) -> None:
        self._clear()
        build_row_widgets(self._root, rows, self._cfg.font_size)
        tk.Label(
            self._root, text=self._hint, fg="#6b7280", bg=BACKGROUND, anchor="w",
            font=(FONT, max(self._cfg.font_size - 4, 8)), wraplength=520, justify="left",
        ).pack(fill="x", padx=12, pady=(8, 8))  # fmt: skip
        self._has_content = True
        self._place_and_show()
        self._schedule_auto_hide()

    def _place_and_show(self) -> None:
        self._root.update_idletasks()
        width, height = self._root.winfo_reqwidth(), self._root.winfo_reqheight()
        area = self._locate_game() or Rect(
            0, 0, self._root.winfo_screenwidth(), self._root.winfo_screenheight()
        )
        x, y = place_overlay(self._cfg.corner, area, (width, height))
        self._root.geometry(f"{width}x{height}+{x}+{y}")
        self._root.deiconify()
        self._visible = True
        if not self._styled:
            self._root.update()
            hwnd = winapi.root_hwnd(self._root.winfo_id())
            winapi.make_overlay_window(hwnd, recordable=self._recordable)
            self._styled = True
        self._root.lift()

    def _schedule_auto_hide(self) -> None:
        seconds = self._cfg.auto_hide_seconds
        self._hide_at = time.monotonic() + seconds if seconds > 0 else None

    def _hide(self) -> None:
        self._root.withdraw()
        self._visible = False

    def _toggle(self) -> None:
        if self._visible:
            self._hide()
        elif self._has_content:
            self._place_and_show()
