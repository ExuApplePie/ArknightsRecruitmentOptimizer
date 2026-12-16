"""Entry points that need the screen, OpenCV or Windows: live overlay and screenshot scan."""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

from .config import Config, config_dir
from .models import OverlayRow, RecruitPool
from .rows import build_rows
from .solver import highlights

log = logging.getLogger(__name__)


def scan_image(image_path: Path, pool: RecruitPool, cfg: Config, *, show_all: bool) -> int:
    """Read tags from a screenshot file and print the recommendations (works on any OS)."""
    import cv2

    from .vision import build_reader

    frame = cv2.imread(str(image_path))
    if frame is None:
        raise ValueError(f"Could not read an image from {image_path}")
    result = build_reader(pool, cfg).read(frame)
    if not result.screen_found:
        print("This does not look like the recruitment screen.")
        return 1
    for detection in result.detections:
        print(f"  {detection.tag:<16} confidence {detection.confidence:.2f} at {detection.box}")
    if len(result.detections) != 5:
        print(f"Expected 5 tags, found {len(result.detections)}.")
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


def run_live(pool: RecruitPool, cfg: Config) -> int:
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
    capture = WindowCapture(cfg.window.title_regex)
    overlay = TkOverlay(cfg.overlay, cfg.hotkeys, capture.window_rect)
    failures = config_dir() / "failures" if cfg.detection.save_failures else None
    app = RecruitApp(pool, cfg, capture, build_reader(pool, cfg), overlay, failures)

    def scan_in_background() -> None:
        threading.Thread(target=app.scan, name="scan", daemon=True).start()

    listener = HotkeyListener(
        {
            "scan": (parse_hotkey(cfg.hotkeys.scan), scan_in_background),
            "toggle overlay": (parse_hotkey(cfg.hotkeys.toggle_overlay), app.toggle_overlay),
            "quit": (parse_hotkey(cfg.hotkeys.quit), app.shutdown),
        }
    )
    conflicts = listener.start()
    notes = [
        OverlayRow("Arknights recruit helper ready", "Open a recruitment slot, then scan", "info")
    ]
    if conflicts:
        notes.append(
            OverlayRow(
                "Hotkey already in use: " + ", ".join(conflicts),
                "Change it in the config file",
                "warning",
            )
        )
    overlay.show(notes)

    stop = threading.Event()
    if cfg.detection.auto_scan:
        log.info("Auto-scan every %.1fs", cfg.detection.auto_scan_interval_seconds)

        def auto_loop() -> None:
            while not stop.wait(cfg.detection.auto_scan_interval_seconds):
                try:
                    app.auto_tick()
                except Exception:
                    log.exception("Auto-scan failed")

        threading.Thread(target=auto_loop, name="auto-scan", daemon=True).start()

    try:
        overlay.run()
    finally:
        stop.set()
        listener.stop()
    return 0
