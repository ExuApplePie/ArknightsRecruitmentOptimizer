"""A small click-through, always-on-top overlay drawn with Tkinter.

Everything that decides *what* to show lives in ``rows.py`` and ``geometry.py`` (both tested);
this file only draws it.
"""

from __future__ import annotations

import logging
import queue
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
}
FONT = "Segoe UI"


def _pretty(combo: str) -> str:
    return "+".join(part.capitalize() for part in combo.split("+"))


class TkOverlay:
    """Thread-safe: `show`, `hide`, `toggle` and `close` may be called from any thread."""

    def __init__(
        self,
        cfg: OverlayConfig,
        hotkeys: HotkeyConfig,
        locate_game: Callable[[], Rect | None],
    ) -> None:
        self._cfg = cfg
        self._hint = (
            f"{_pretty(hotkeys.scan)} scan   {_pretty(hotkeys.toggle_overlay)} hide   "
            f"{_pretty(hotkeys.quit)} quit"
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
        self._hide_job: str | None = None

    # -- thread-safe API ------------------------------------------------------------------
    def show(self, rows: list[OverlayRow]) -> None:
        self._jobs.put(lambda: self._render(rows))

    def hide(self) -> None:
        self._jobs.put(self._hide)

    def toggle(self) -> None:
        self._jobs.put(self._toggle)

    def close(self) -> None:
        self._jobs.put(self._root.quit)

    def run(self) -> None:
        """Run the Tk loop on the calling thread until `close` is called."""
        self._root.after(40, self._pump)
        self._root.mainloop()
        self._root.destroy()

    # -- Tk thread only -------------------------------------------------------------------
    def _pump(self) -> None:
        try:
            while True:
                self._jobs.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            log.exception("Overlay update failed")
        self._root.after(40, self._pump)

    def _clear(self) -> None:
        for child in self._root.winfo_children():
            child.destroy()

    def _render(self, rows: list[OverlayRow]) -> None:
        self._clear()
        size = self._cfg.font_size
        for row in rows:
            colour = KIND_COLOURS.get(row.kind, HEADING)
            tk.Label(
                self._root, text=row.heading, fg=colour, bg=BACKGROUND, anchor="w",
                justify="left", font=(FONT, size, "bold"), wraplength=520,
            ).pack(fill="x", padx=12, pady=(8, 0))  # fmt: skip
            if row.detail:
                tk.Label(
                    self._root, text=row.detail, fg=DETAIL, bg=BACKGROUND, anchor="w",
                    justify="left", font=(FONT, size - 2), wraplength=520,
                ).pack(fill="x", padx=12)  # fmt: skip
        tk.Label(
            self._root, text=self._hint, fg="#6b7280", bg=BACKGROUND, anchor="w",
            font=(FONT, max(size - 4, 8)),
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
            winapi.make_overlay_window(winapi.root_hwnd(self._root.winfo_id()))
            self._styled = True
        self._root.lift()

    def _schedule_auto_hide(self) -> None:
        if self._hide_job is not None:
            self._root.after_cancel(self._hide_job)
            self._hide_job = None
        if self._cfg.auto_hide_seconds > 0:
            self._hide_job = self._root.after(int(self._cfg.auto_hide_seconds * 1000), self._hide)

    def _hide(self) -> None:
        self._root.withdraw()
        self._visible = False

    def _toggle(self) -> None:
        if self._visible:
            self._hide()
        elif self._has_content:
            self._place_and_show()
