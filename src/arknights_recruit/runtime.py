"""Entry points that need the screen, OpenCV or Windows: live overlay and screenshot scan."""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

from .config import Config, config_dir, default_config_path, ensure_config_file
from .models import EXPECTED_TAGS, OverlayRow, RecruitPool
from .rows import build_rows
from .solver import highlights

log = logging.getLogger(__name__)


def scan_image(image_path: Path, pool: RecruitPool, cfg: Config, *, show_all: bool) -> int:
    """Read tags from a screenshot file and print the recommendations (works on any OS)."""
    from .vision import build_reader
    from .vision.images import read_image

    frame = read_image(image_path)
    if frame is None:
        raise ValueError(f"Could not read an image from {image_path}")
    result = build_reader(pool, cfg).read(frame)
    if not result.screen_found:
        print("This does not look like the recruitment screen.")
        return 1
    for detection in result.detections:
        print(f"  {detection.tag:<16} confidence {detection.confidence:.2f} at {detection.box}")
    if len(result.detections) != EXPECTED_TAGS:
        print(f"Expected {EXPECTED_TAGS} tags, found {len(result.detections)}.")
        return 1
    if not result.is_reliable(cfg.detection.min_confidence):
        print("Could not read the tags reliably, so no combinations are shown.")
        return 1
    if show_all:
        from .cli import print_all

        print_all(pool, list(result.tags), cfg.solver.minutes)
        return 0
    found = highlights(
        pool,
        result.tags,
        minutes=cfg.solver.minutes,
        min_guaranteed_stars=cfg.solver.min_guaranteed_stars,
        include_robot_one_star=cfg.solver.robot_one_star,
    )
    for row in build_rows(found, 1000, 1000):
        print(f"  [{row.kind}] {row.heading}: {row.detail}")
    return 0


def run_live(pool: RecruitPool, cfg: Config, *, recordable: bool = False) -> int:
    """Start the overlay and wait for the hotkeys (Windows only)."""
    if sys.platform != "win32":
        raise ValueError(
            "The live overlay needs Windows. Use `ark-recruit scan IMAGE` or `solve` here."
        )
    from . import winapi
    from .app import RecruitApp
    from .capture import WindowCapture
    from .hotkeys import HotkeyListener, parse_hotkey
    from .overlay.tk_overlay import TkOverlay
    from .vision import build_reader

    winapi.enable_dpi_awareness()
    try:  # first run: leave a commented settings file where the user can find it
        config_path, created = ensure_config_file(default_config_path())
        if created:
            log.info("Wrote default settings to %s", config_path)
    except OSError:
        log.warning("Could not create the settings file", exc_info=True)
    capture = WindowCapture(cfg.window.title_regex)
    overlay = TkOverlay(cfg.overlay, cfg.hotkeys, capture.window_rect, recordable=recordable)
    failures = config_dir() / "failures" if cfg.detection.save_failures else None
    app = RecruitApp(pool, cfg, capture, build_reader(pool, cfg), overlay, failures)

    def scan_in_background() -> None:
        threading.Thread(target=app.scan, name="scan", daemon=True).start()

    def toggle_watch() -> None:
        app.toggle_watching()

    listener = HotkeyListener(
        {
            "scan": (parse_hotkey(cfg.hotkeys.scan), scan_in_background),
            "toggle overlay": (parse_hotkey(cfg.hotkeys.toggle_overlay), app.toggle_overlay),
            "watch": (parse_hotkey(cfg.hotkeys.toggle_watch), toggle_watch),
            "quit": (parse_hotkey(cfg.hotkeys.quit), app.shutdown),
        }
    )
    conflicts = listener.start()
    ready = OverlayRow(
        "Arknights recruit helper ready",
        f"Press {cfg.hotkeys.toggle_watch} to watch (reads every recruitment screen by "
        f"itself) or {cfg.hotkeys.scan} to scan once. "
        "Change keys: run `ark-recruit config open`",
        "info",
    )
    warnings = []
    if conflicts:
        warnings.append(
            OverlayRow(
                "Hotkey already in use: " + ", ".join(conflicts),
                "Run `ark-recruit config set hotkeys.scan <keys>` or `config open`",
                "warning",
            )
        )
    if cfg.detection.auto_scan:  # start in watch mode without a key press
        app.start_watching(warnings)
    else:
        overlay.show([ready, *warnings])

    try:
        overlay.run()
    finally:
        app.stop_watching_quietly()
        listener.stop()
    return 0
