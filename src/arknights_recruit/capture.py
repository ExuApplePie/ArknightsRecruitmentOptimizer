"""Grab the game window's pixels from the desktop (Windows)."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np

from . import winapi
from .geometry import Rect
from .watch import strip_box

log = logging.getLogger(__name__)


class WindowCapture:
    """Finds the game window by title and captures its client area as a BGR image.

    Capture goes through the desktop compositor (via ``mss``), so it works for DirectX games
    in windowed or borderless mode, but another window covering the game will be captured too.
    """

    def __init__(self, title_regex: str) -> None:
        self._pattern = re.compile(title_regex)
        self._last_title = ""
        self._cursor: tuple[int, int] | None = None
        self._hwnd = 0  # the window found last time, so watch checks need not search again
        # Every grab runs on this one thread with one mss object. Scans and watch mode start new
        # threads, and an mss object per thread leaked its bitmap and handles on every scan.
        self._grabber = ThreadPoolExecutor(max_workers=1, thread_name_prefix="capture")
        self._mss: Any = None

    def window_rect(self) -> Rect | None:
        info = winapi.find_window(self._pattern)
        return info.client if info else None

    def cursor_position(self) -> tuple[int, int] | None:
        """Mouse position in the last grabbed frame's pixels, or None if outside the window."""
        return self._cursor

    def _screen(self) -> Any:
        """The mss object; only ever called on the grabber thread."""
        if self._mss is None:
            import mss

            factory = getattr(mss, "MSS", None) or mss.mss  # `mss.mss` is the older name
            self._mss = factory()
        return self._mss

    def _window(self, *, search: bool) -> winapi.WindowInfo | None:
        """The game window. With `search` False a still-valid remembered window is reused,
        which costs microseconds instead of walking every top-level window."""
        if not search and self._hwnd:
            info = winapi.window_info(self._hwnd, self._last_title)
            if info is not None:
                return info
        info = winapi.find_window(self._pattern)
        self._hwnd = info.hwnd if info else 0
        if info is not None and info.title != self._last_title:
            log.info("Using window %r (%dx%d)", info.title, info.client.width, info.client.height)
            self._last_title = info.title
        return info

    def _grab_region(self, left: int, top: int, width: int, height: int) -> Any:
        region = {"left": left, "top": top, "width": width, "height": height}

        def grab() -> Any:
            shot = self._screen().grab(region)
            return np.ascontiguousarray(np.asarray(shot)[:, :, :3])  # BGRA -> BGR

        return self._grabber.submit(grab).result()

    def grab(self) -> Any | None:
        info = self._window(search=True)
        if info is None:
            return None
        self._cursor = self._cursor_in(info.client)
        return self._grab_region(
            info.client.left, info.client.top, info.client.width, info.client.height
        )

    def grab_strip(self) -> Any | None:
        """Just the strip of the window holding the tag buttons: about a third of the cost of a
        full grab, for the cheap change check in watch mode. None if the game is not there."""
        info = self._window(search=False)
        if info is None:
            return None
        left, top, width, height = strip_box(info.client.width, info.client.height)
        return self._grab_region(info.client.left + left, info.client.top + top, width, height)

    @staticmethod
    def _cursor_in(client: Rect) -> tuple[int, int] | None:
        pos = winapi.cursor_pos()
        if pos is None:
            return None
        x, y = pos[0] - client.left, pos[1] - client.top
        return (x, y) if 0 <= x < client.width and 0 <= y < client.height else None
