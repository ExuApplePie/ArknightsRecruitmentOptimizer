"""User settings, loaded from a TOML file with validated defaults.

Replaces editing ``const.py`` and rebuilding the executable: change the file, restart the app.
"""

from __future__ import annotations

import json
import logging
import os
import re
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
    toggle_watch: str = "ctrl+alt+w"  # start/stop watching: read every recruitment screen itself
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
    auto_scan_interval_seconds: float = 0.25  # how often watch mode looks (cheap strip check)
    save_failures: bool = True  # keep screenshots of unreadable scans for the test suite
    collect_tag_samples: bool = False  # EXPERIMENTAL: save pictures of tags with no template
    min_confidence: float = 0.6
    tesseract_dir: str = ""  # folder with libtesseract-5.dll and tessdata; empty = search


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


SECTIONS: dict[str, type[Any]] = {
    "window": WindowConfig,
    "hotkeys": HotkeyConfig,
    "overlay": OverlayConfig,
    "solver": SolverConfig,
    "detection": DetectionConfig,
    "logging": LoggingConfig,
}


def _validate(cfg: Config) -> Config:
    try:
        re.compile(cfg.window.title_regex)
    except re.error as exc:
        raise ConfigError(f"[window] title_regex is not a valid pattern: {exc}") from exc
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
    if not 0.05 <= cfg.detection.auto_scan_interval_seconds <= 10:
        raise ConfigError("[detection] auto_scan_interval_seconds must be between 0.05 and 10")
    hotkeys = [
        cfg.hotkeys.scan,
        cfg.hotkeys.toggle_overlay,
        cfg.hotkeys.toggle_watch,
        cfg.hotkeys.quit,
    ]
    used: set[tuple[int, int]] = set()
    for combo in hotkeys:
        try:
            parsed = parse_hotkey(combo)
        except ValueError as exc:
            raise ConfigError(f"[hotkeys] {exc}") from exc
        if (parsed.modifiers, parsed.vk) in used:
            raise ConfigError("[hotkeys] each action needs a different key combination")
        used.add((parsed.modifiers, parsed.vk))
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
    for key in raw:
        if key not in SECTIONS:
            log.warning("Ignoring unknown config section [%s]", key)
    built = {
        name: _section(cls, raw.get(name, {}), name)
        for name, cls in SECTIONS.items()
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


def ensure_config_file(path: Path | None = None) -> tuple[Path, bool]:
    """Make sure a commented settings file exists; returns (path, whether it was just created)."""
    path = path or default_config_path()
    if path.exists():
        return path, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    return path, True


def set_setting(text: str, dotted_key: str, value: str) -> str:
    """`text` with `[section] key = value` replaced (or added), validated as a whole.

    `value` is read as a TOML literal when it is one (`0.9`, `true`) and as a string otherwise
    (`ctrl+shift+s`). Raises ConfigError, leaving the caller's text untouched, if the result
    would not be a valid configuration.
    """
    section, _, key = dotted_key.partition(".")
    if not section or not key:
        raise ConfigError("Name a setting as section.key, for example hotkeys.scan")
    if section not in SECTIONS or key not in {f.name for f in fields(SECTIONS[section])}:
        raise ConfigError(f"There is no setting called {dotted_key}")
    try:
        literal = tomllib.loads(f"v = {value}")["v"]
        rendered = value if not isinstance(literal, str) else json.dumps(literal)
    except tomllib.TOMLDecodeError:
        rendered = json.dumps(value)
    line = f"{key} = {rendered}"
    lines = text.splitlines()
    header = re.compile(rf"^\s*\[{re.escape(section)}\]\s*(#.*)?$")
    any_header = re.compile(r"^\s*\[.+\]\s*(#.*)?$")
    key_line = re.compile(rf"^\s*{re.escape(key)}\s*=")
    start = next((i for i, row in enumerate(lines) if header.match(row)), None)
    if start is None:
        lines += ["", f"[{section}]", line]
    else:
        end = next(
            (i for i in range(start + 1, len(lines)) if any_header.match(lines[i])), len(lines)
        )
        hit = next((i for i in range(start + 1, end) if key_line.match(lines[i])), None)
        if hit is None:
            lines.insert(start + 1, line)
        else:
            comment = re.search(r"\s+#.*$", lines[hit])  # keep a trailing comment
            lines[hit] = line + (comment.group(0) if comment else "")
    updated = "\n".join(lines) + "\n"
    parse_config(updated)  # bad values raise ConfigError
    return updated


DEFAULT_CONFIG_TEXT = """\
# Arknights recruitment helper settings. Delete a line to use its default.

[window]
# Matched against the game window's title (regular expression).
title_regex = "^Arknights$"

[hotkeys]
# Modifier combinations avoid firing while you type elsewhere.
scan = "ctrl+alt+r"
toggle_overlay = "ctrl+alt+h"
toggle_watch = "ctrl+alt+w"       # press once to start watching, again to stop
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
robot_one_star = true       # show 1-star-only combinations (Robot, Elemental, ...); false hides them all

[detection]
auto_scan = false           # watch for the recruitment screen instead of waiting for the hotkey
auto_scan_interval_seconds = 0.25   # how often watch mode checks the screen (cheap)
save_failures = true        # keep screenshots of unreadable scans to improve detection
collect_tag_samples = false # EXPERIMENTAL: save button pictures of tags that have no template
min_confidence = 0.6
tesseract_dir = ""          # only if Tesseract is installed somewhere unusual

[logging]
level = "INFO"              # DEBUG, INFO, WARNING, ERROR
file = ""                   # empty = log file next to this config
"""
