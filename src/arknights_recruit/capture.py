"""Grab the game window's pixels from the desktop (Windows)."""

from __future__ import annotations

import logging
import re
from typing import Any

import numpy as np

from . import winapi
from .geometry import Rect

log = logging.getLogger(__name__)


class WindowCapture:
    """Finds the game window by title and captures its client area as a BGR image.

    Capture goes through the desktop compositor (via ``mss``), so it works for DirectX games
    in windowed or borderless mode, but another window covering the game will be captured too.
    """

    def __init__(self, title_regex: str) -> None:
        self._pattern = re.compile(title_regex)
        self._last_title = ""

    def window_rect(self) -> Rect | None:
        info = winapi.find_window(self._pattern)
        return info.client if info else None

    def grab(self) -> Any | None:
        import mss

        info = winapi.find_window(self._pattern)
        if info is None:
            return None
        if info.title != self._last_title:
            log.info("Using window %r (%dx%d)", info.title, info.client.width, info.client.height)
            self._last_title = info.title
        region = {
            "left": info.client.left,
            "top": info.client.top,
            "width": info.client.width,
            "height": info.client.height,
        }
        with mss.mss() as screen:
            shot = screen.grab(region)
        return np.ascontiguousarray(np.asarray(shot)[:, :, :3])  # BGRA -> BGR
