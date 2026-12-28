"""Thin ctypes wrappers for the few Windows calls the app needs (no pywin32 dependency)."""

from __future__ import annotations

import ctypes
import logging
import re
import sys
from ctypes import wintypes
from dataclasses import dataclass

from .geometry import Rect

log = logging.getLogger(__name__)

if sys.platform != "win32":  # pragma: no cover - this module is only used on Windows
    raise ImportError("arknights_recruit.winapi is only available on Windows")

user32 = ctypes.windll.user32
shcore = ctypes.windll.shcore

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011
GA_ROOT = 2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x10, 0x20
HWND_TOPMOST = -1

user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]


@dataclass(frozen=True, slots=True)
class WindowInfo:
    hwnd: int
    title: str
    client: Rect  # client area in physical screen pixels


def enable_dpi_awareness() -> None:
    """Make coordinates physical pixels, so window rectangles match screen capture."""
    try:
        # PER_MONITOR_AWARE_V2
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except (AttributeError, OSError):
        pass
    try:
        shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        user32.SetProcessDPIAware()


def _title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def client_rect_on_screen(hwnd: int) -> Rect:
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return Rect(origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom)


def window_info(hwnd: int, title: str) -> WindowInfo | None:
    """`hwnd` as a WindowInfo if it is still a visible, non-minimised window, else None.

    A cheap re-check of a window found earlier (a few calls) instead of a full search.
    """
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    client = client_rect_on_screen(hwnd)
    return WindowInfo(hwnd, title, client) if client.area > 0 else None


def find_window(pattern: re.Pattern[str]) -> WindowInfo | None:
    """The largest visible, non-minimised top-level window whose title matches `pattern`."""
    matches: list[WindowInfo] = []

    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        title = _title(hwnd)
        if title and pattern.search(title):
            client = client_rect_on_screen(hwnd)
            if client.area > 0:
                matches.append(WindowInfo(hwnd, title, client))
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
    user32.EnumWindows(callback, 0)
    return max(matches, key=lambda w: w.client.area, default=None)


def cursor_pos() -> tuple[int, int] | None:
    """Mouse position in physical screen pixels."""
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return None
    return point.x, point.y


def root_hwnd(child_hwnd: int) -> int:
    """Tk reports a child window handle; the styles must be applied to its top-level parent."""
    return int(user32.GetAncestor(child_hwnd, GA_ROOT) or child_hwnd)


def make_overlay_window(hwnd: int, *, recordable: bool = False) -> None:
    """Click-through, never takes focus, hidden from the taskbar.

    Also invisible to screen capture, unless `recordable`.
    """
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style)
    # Keeps our own overlay out of the frames we capture, so it cannot confuse tag reading.
    if not recordable and not user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
        log.warning("Could not hide the overlay from screen capture (needs Windows 10 2004+)")
    user32.SetWindowPos(
        hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_FRAMECHANGED
    )
