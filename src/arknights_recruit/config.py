"""User settings, loaded from a TOML file with validated defaults.

Replaces editing ``const.py`` and rebuilding the executable: change the file, restart the app.
"""

from __future__ import annotations

import logging
import os
import sys
import tomllib
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

from .hotkeys import parse_hotkey

log = logging.getLogger(__name__)

CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class ConfigError(ValueError):
    """The configuration file contains an invalid value."""


@dataclass(frozen=True, slots=True)
class WindowConfig:
    # Regular expression matched against window titles. Confirm against the real client.
    title_regex: str = r"^Arknights$"


@dataclass(frozen=True, slots=True)
class HotkeyConfig:
    # Modifier combinations avoid the global-typing collisions of single keys like "1" or ".".
    scan: str = "ctrl+alt+r"
    toggle_overlay: str = "ctrl+alt+h"
    quit: str = "ctrl+alt+q"


@dataclass(frozen=True, slots=True)
class OverlayConfig:
    opacity: float = 0.92
    corner: str = "top-right"
    max_rows: int = 8
    font_size: int = 13
    auto_hide_seconds: float = 0.0  # 0 = stay until toggled or the next scan


@dataclass(frozen=True, slots=True)
class SolverConfig:
    minutes: int = 540
    min_guaranteed_stars: int = 4
    robot_one_star: bool = True


@dataclass(frozen=True, slots=True)
class DetectionConfig:
    auto_scan: bool = False
    auto_scan_interval_seconds: float = 1.5
    save_failures: bool = True  # keep screenshots of unreadable scans for the test suite
    min_confidence: float = 0.6


@dataclass(frozen=True, slots=True)
class LoggingConfig:
    level: str = "INFO"
    file: str = ""  # empty = default location next to the config file


@dataclass(frozen=True, slots=True)
class Config:
    window: WindowConfig = field(default_factory=WindowConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    solver: SolverConfig = field(default_factory=SolverConfig)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "ark-recruit"


def default_config_path() -> Path:
    return config_dir() / "config.toml"


def _section(cls: type[Any], raw: dict[str, Any], name: str) -> Any:
    known = {f.name: f for f in fields(cls)}
    for key in raw:
        if key not in known:
            log.warning("Ignoring unknown setting [%s] %s", name, key)
    kwargs: dict[str, Any] = {}
    default = cls()
    for key, value in raw.items():
        if key not in known:
            continue
        expected = type(getattr(default, key))
        ok = isinstance(value, expected) or (expected is float and isinstance(value, int))
        if not ok or (expected is int and isinstance(value, bool)):
            raise ConfigError(f"[{name}] {key} must be {expected.__name__}, got {value!r}")
        kwargs[key] = float(value) if expected is float else value
    return replace(default, **kwargs)


def _validate(cfg: Config) -> Config:
    if cfg.overlay.corner not in CORNERS:
        raise ConfigError(f"[overlay] corner must be one of {CORNERS}")
    if not 0.2 <= cfg.overlay.opacity <= 1.0:
        raise ConfigError("[overlay] opacity must be between 0.2 and 1.0")
    if cfg.overlay.max_rows < 1:
        raise ConfigError("[overlay] max_rows must be at least 1")
    if not 10 <= cfg.solver.minutes <= 540:
        raise ConfigError("[solver] minutes must be between 10 and 540")
    if not 1 <= cfg.solver.min_guaranteed_stars <= 6:
        raise ConfigError("[solver] min_guaranteed_stars must be between 1 and 6")
    if cfg.logging.level.upper() not in LOG_LEVELS:
        raise ConfigError(f"[logging] level must be one of {LOG_LEVELS}")
    if not 0.0 < cfg.detection.min_confidence <= 1.0:
        raise ConfigError("[detection] min_confidence must be in (0, 1]")
    hotkeys = [cfg.hotkeys.scan, cfg.hotkeys.toggle_overlay, cfg.hotkeys.quit]
    if len({h.lower() for h in hotkeys}) != len(hotkeys):
        raise ConfigError("[hotkeys] each action needs a different key combination")
    for combo in hotkeys:
        try:
            parsed = parse_hotkey(combo)
        except ValueError as exc:
            raise ConfigError(f"[hotkeys] {exc}") from exc
        if parsed.is_single_key:
            log.warning(
                "Hotkey %r is a single key and will fire while you type in any app; "
                "use a modifier combination such as ctrl+alt+r.",
                combo,
            )
    return cfg


def parse_config(text: str) -> Config:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Config file is not valid TOML: {exc}") from exc
    sections = {f.name: f.type for f in fields(Config)}
    for key in raw:
        if key not in sections:
            log.warning("Ignoring unknown config section [%s]", key)
    classes = {
        "window": WindowConfig,
        "hotkeys": HotkeyConfig,
        "overlay": OverlayConfig,
        "solver": SolverConfig,
        "detection": DetectionConfig,
        "logging": LoggingConfig,
    }
    built = {
        name: _section(cls, raw.get(name, {}), name)
        for name, cls in classes.items()
        if isinstance(raw.get(name, {}), dict)
    }
    return _validate(Config(**built))


def load_config(path: Path | None = None) -> Config:
    """Load `path` (or the default location). A missing default file means all defaults."""
    explicit = path is not None
    path = path or default_config_path()
    if not path.exists():
        if explicit:
            raise ConfigError(f"Config file not found: {path}")
        log.debug("No config file at %s; using defaults", path)
        return _validate(Config())
    log.debug("Reading config %s", path)
    return parse_config(path.read_text(encoding="utf-8"))


DEFAULT_CONFIG_TEXT = """\
# Arknights recruitment helper settings. Delete a line to use its default.

[window]
# Matched against the game window's title (regular expression).
title_regex = "^Arknights$"

[hotkeys]
# Modifier combinations avoid firing while you type elsewhere.
scan = "ctrl+alt+r"
toggle_overlay = "ctrl+alt+h"
quit = "ctrl+alt+q"

[overlay]
opacity = 0.92
corner = "top-right"        # top-left, top-right, bottom-left, bottom-right
max_rows = 8
font_size = 13
auto_hide_seconds = 0.0     # 0 = keep showing until toggled or the next scan

[solver]
minutes = 540               # recruitment duration to evaluate (540 = 9:00:00)
min_guaranteed_stars = 4    # show combinations that guarantee at least this rarity
robot_one_star = true       # also show Robot combinations that can give 1-star operators

[detection]
auto_scan = false           # watch for the recruitment screen instead of waiting for the hotkey
auto_scan_interval_seconds = 1.5
save_failures = true        # keep screenshots of unreadable scans to improve detection
min_confidence = 0.6

[logging]
level = "INFO"              # DEBUG, INFO, WARNING, ERROR
file = ""                   # empty = log file next to this config
"""
