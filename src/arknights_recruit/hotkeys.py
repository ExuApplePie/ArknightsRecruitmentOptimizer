"""Global hotkeys via the Windows ``RegisterHotKey`` API.

Compared with a keyboard hook this needs no administrator rights, never sees other keystrokes,
and reports a conflict when another program already owns the combination.
"""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
    "super": MOD_WIN,
}

# Virtual-key codes for non-alphanumeric keys.
_NAMED_KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08, "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "`": 0xC0, "grave": 0xC0, "backtick": 0xC0, "-": 0xBD, "minus": 0xBD, "=": 0xBB,
    "equals": 0xBB, ",": 0xBC, "comma": 0xBC, ".": 0xBE, "period": 0xBE, "/": 0xBF,
    "slash": 0xBF, ";": 0xBA, "semicolon": 0xBA, "'": 0xDE, "quote": 0xDE, "[": 0xDB,
    "]": 0xDD, "\\": 0xDC,
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Hotkey:
    modifiers: int
    vk: int
    text: str

    @property
    def is_single_key(self) -> bool:
        return self.modifiers == 0


def parse_hotkey(text: str) -> Hotkey:
    """Parse ``"ctrl+alt+r"`` into modifier flags and a virtual-key code."""
    parts = [p.strip().casefold() for p in text.split("+")]
    if not parts or any(p == "" for p in parts):
        raise ValueError(f"Empty part in hotkey {text!r}")
    modifiers = 0
    key: str | None = None
    for part in parts:
        if part in _MODIFIERS:
            flag = _MODIFIERS[part]
            if modifiers & flag:
                raise ValueError(f"Modifier {part!r} repeated in hotkey {text!r}")
            modifiers |= flag
        elif key is not None:
            raise ValueError(f"Hotkey {text!r} has more than one non-modifier key")
        else:
            key = part
    if key is None:
        raise ValueError(f"Hotkey {text!r} has no key, only modifiers")
    return Hotkey(modifiers, _virtual_key(key, text), text)


def _virtual_key(key: str, original: str) -> int:
    if len(key) == 1 and key.isascii() and key.isalnum():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return 0x70 + int(key[1:]) - 1
    if key in _NAMED_KEYS:
        return _NAMED_KEYS[key]
    raise ValueError(f"Unknown key {key!r} in hotkey {original!r}")


class HotkeyListener:
    """Registers hotkeys on a background thread and calls the matching callback when pressed."""

    def __init__(self, bindings: dict[str, tuple[Hotkey, Callable[[], None]]]) -> None:
        self._bindings = bindings
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._failed: list[str] = []

    def start(self) -> list[str]:
        """Start listening. Returns the names of hotkeys another program already owns."""
        if sys.platform != "win32":
            raise RuntimeError("Global hotkeys are only supported on Windows.")
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5)
        return list(self._failed)

    def stop(self) -> None:
        if sys.platform == "win32" and self._thread_id:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _run(self) -> None:  # pragma: no cover - needs Windows
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        ids: dict[int, str] = {}
        for index, (name, (hotkey, _)) in enumerate(self._bindings.items(), start=1):
            if user32.RegisterHotKey(None, index, hotkey.modifiers | MOD_NOREPEAT, hotkey.vk):
                ids[index] = name
                log.info("Hotkey %s registered for %s", hotkey.text, name)
            else:
                self._failed.append(name)
                log.warning(
                    "Could not register %s for %s; another program probably uses it. "
                    "Change it in the config file.",
                    hotkey.text,
                    name,
                )
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                    name = ids[msg.wParam]
                    try:
                        self._bindings[name][1]()
                    except Exception:
                        log.exception("Hotkey handler %s failed", name)
        finally:
            for index in ids:
                user32.UnregisterHotKey(None, index)
