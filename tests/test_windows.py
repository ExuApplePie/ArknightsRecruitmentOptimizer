"""The Windows layers: hotkeys, capture, the overlay window and how `run_live` wires them up."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from typing import Any

import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("needs Windows APIs", allow_module_level=True)

import ctypes
import dataclasses

from arknights_recruit import app, capture, hotkeys, runtime, vision, winapi
from arknights_recruit.config import Config
from arknights_recruit.geometry import Rect
from arknights_recruit.models import RecruitPool
from arknights_recruit.overlay import tk_overlay

pytestmark = pytest.mark.windows

WM_HOTKEY = 0x0312


# -- hotkeys -------------------------------------------------------------------------------
def test_a_hotkey_message_runs_the_matching_callback() -> None:
    pressed: list[str] = []
    done = threading.Event()

    def second() -> None:
        pressed.append("second")
        done.set()

    listener = hotkeys.HotkeyListener(
        {
            "first": (hotkeys.parse_hotkey("ctrl+alt+shift+f23"), lambda: pressed.append("first")),
            "second": (hotkeys.parse_hotkey("ctrl+alt+shift+f24"), second),
        }
    )
    assert listener.start() == []
    try:
        # The message Windows sends on a key press; ids count from 1, so 99 belongs to nobody.
        for hotkey_id in (99, 2):
            ctypes.windll.user32.PostThreadMessageW(listener._thread_id, WM_HOTKEY, hotkey_id, 0)
        assert done.wait(timeout=5)
    finally:
        listener.stop()
    assert pressed == ["second"]


# -- capture -------------------------------------------------------------------------------
class FakeScreen:
    """Returns BGRA pixels as mss does: blue 1, green 2, red 3."""

    def grab(self, region: dict[str, int]) -> np.ndarray:
        return np.full((region["height"], region["width"], 4), (1, 2, 3, 255), np.uint8)


def test_capture_returns_the_window_in_bgr_order(monkeypatch: pytest.MonkeyPatch) -> None:
    info = winapi.WindowInfo(1, "Arknights", Rect(10, 20, 330, 200))
    monkeypatch.setattr(winapi, "find_window", lambda pattern: info)
    source = capture.WindowCapture("^Arknights$")
    monkeypatch.setattr(source, "_screen", lambda: FakeScreen())
    frame = source.grab()
    assert frame is not None and frame.shape == (180, 320, 3)
    assert frame[0, 0].tolist() == [1, 2, 3]


def test_capture_returns_nothing_without_a_game_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(winapi, "find_window", lambda pattern: None)
    assert capture.WindowCapture("^Arknights$").grab() is None


def test_grabs_from_many_threads_share_one_screen_object(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every scan is a new thread; an mss object per thread leaked memory and handles."""
    import mss

    made: list[int] = []
    used: set[int] = set()

    class Screen(FakeScreen):
        def __init__(self) -> None:
            made.append(threading.get_ident())

        def grab(self, region: dict[str, int]) -> np.ndarray:
            used.add(threading.get_ident())
            return super().grab(region)

    info = winapi.WindowInfo(1, "Arknights", Rect(0, 0, 32, 18))
    monkeypatch.setattr(winapi, "find_window", lambda pattern: info)
    monkeypatch.setattr(mss, "MSS", Screen, raising=False)
    source = capture.WindowCapture("^Arknights$")
    for _ in range(3):
        thread = threading.Thread(target=source.grab)
        thread.start()
        thread.join()
    assert len(made) == 1 and used == set(made)


# -- overlay window ------------------------------------------------------------------------
def test_overlay_window_lets_clicks_through_and_never_takes_focus() -> None:
    root = tk.Tk()
    try:
        root.overrideredirect(True)
        root.geometry("50x50+0+0")
        root.update()
        hwnd = winapi.root_hwnd(root.winfo_id())
        winapi.make_overlay_window(hwnd, recordable=True)
        style = winapi.user32.GetWindowLongPtrW(hwnd, winapi.GWL_EXSTYLE)
        for flag in (
            winapi.WS_EX_LAYERED,
            winapi.WS_EX_TRANSPARENT,
            winapi.WS_EX_TOOLWINDOW,
            winapi.WS_EX_NOACTIVATE,
        ):
            assert style & flag == flag, hex(flag)
    finally:
        root.destroy()


# -- run_live wiring -----------------------------------------------------------------------
def test_each_hotkey_is_wired_to_its_action(
    pool: RecruitPool, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    calls: list[str] = []
    scanned = threading.Event()
    bindings: dict[str, Any] = {}

    class FakeApp:
        def __init__(self, *args: Any) -> None:
            pass

        def scan(self) -> None:
            calls.append("scan")
            scanned.set()

        def toggle_overlay(self) -> None:
            calls.append("toggle overlay")

        def toggle_watching(self) -> None:
            calls.append("watch")

        def shutdown(self) -> None:
            calls.append("quit")

        def start_watching(self) -> None:
            calls.append("auto watch")

        def stop_watching_quietly(self) -> None:
            pass

    class FakeListener:
        def __init__(self, given: dict[str, Any]) -> None:
            bindings.update(given)

        def start(self) -> list[str]:
            return []

        def stop(self) -> None:
            pass

    class FakeOverlay:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def show(self, rows: list[Any]) -> None:
            pass

        def run(self) -> None:
            for name, (_, press) in bindings.items():
                calls.clear()
                press()
                if name == "scan":
                    assert scanned.wait(timeout=5)
                assert calls == [name]

    monkeypatch.setenv("APPDATA", str(tmp_path))  # run_live writes the settings file
    monkeypatch.setattr(winapi, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(app, "RecruitApp", FakeApp)
    monkeypatch.setattr(hotkeys, "HotkeyListener", FakeListener)
    monkeypatch.setattr(tk_overlay, "TkOverlay", FakeOverlay)
    monkeypatch.setattr(vision, "build_reader", lambda pool, cfg: None)

    assert runtime.run_live(pool, Config()) == 0
    assert set(bindings) == {"scan", "toggle overlay", "watch", "quit"}


def test_auto_scan_start_still_shows_a_hotkey_conflict(
    pool: RecruitPool, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    cards: list[list[str]] = []

    class Listener:
        def __init__(self, bindings: dict[str, Any]) -> None:
            pass

        def start(self) -> list[str]:
            return ["scan"]

        def stop(self) -> None:
            pass

    class Overlay:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def show(self, rows: list[Any]) -> None:
            cards.append([r.heading for r in rows])

        def run(self) -> None:
            pass

    class NoWindow:
        def __init__(self, pattern: str) -> None:
            pass

        def window_rect(self) -> None:
            return None

        def grab(self) -> None:
            return None

        def grab_strip(self) -> None:
            return None

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(winapi, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(capture, "WindowCapture", NoWindow)
    monkeypatch.setattr(hotkeys, "HotkeyListener", Listener)
    monkeypatch.setattr(tk_overlay, "TkOverlay", Overlay)
    monkeypatch.setattr(vision, "build_reader", lambda pool, cfg: None)

    cfg = Config()
    cfg = dataclasses.replace(cfg, detection=dataclasses.replace(cfg.detection, auto_scan=True))
    assert runtime.run_live(pool, cfg) == 0
    assert "Hotkey already in use: scan" in cards[-1]
