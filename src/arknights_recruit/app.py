"""Wires capture -> tag reading -> solving -> overlay, independent of how each is implemented."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from .config import Config
from .models import OverlayRow, RecruitPool, ScanResult
from .rows import build_rows, nothing_to_show_row
from .solver import highlights

log = logging.getLogger(__name__)

EXPECTED_TAGS = 5


class FrameSource(Protocol):
    def grab(self) -> Any | None:
        """A BGR image (numpy array) of the game window, or None if it is not available."""


class TagReader(Protocol):
    def read(self, frame: Any) -> ScanResult:
        """Find and classify the recruitment tags in `frame`."""


class OverlayView(Protocol):
    def show(self, rows: list[OverlayRow]) -> None: ...
    def hide(self) -> None: ...
    def toggle(self) -> None: ...
    def close(self) -> None: ...


class RecruitApp:
    """Owns the scan -> solve -> display cycle. Safe to trigger from any thread."""

    def __init__(
        self,
        pool: RecruitPool,
        config: Config,
        source: FrameSource,
        reader: TagReader,
        overlay: OverlayView,
        failures_dir: Path | None = None,
    ) -> None:
        self.pool = pool
        self.config = config
        self.source = source
        self.reader = reader
        self.overlay = overlay
        self.failures_dir = failures_dir
        self._lock = threading.Lock()
        self.last_tags: tuple[str, ...] = ()
        self._auto_shown_for: tuple[str, ...] | None = None

    # -- manual scan (hotkey) -------------------------------------------------------------
    def scan(self) -> list[OverlayRow]:
        with self._lock:
            frame = self.source.grab()
            if frame is None:
                log.warning("Game window not found (pattern %r)", self.config.window.title_regex)
                rows = [OverlayRow("Game window not found", "Is Arknights open?", "warning")]
            else:
                result = self.reader.read(frame)
                rows = self._rows_for(result)
                if result.screen_found and not self._is_reliable(result):
                    self._save_failure(frame, result)
        self.overlay.show(rows)
        return rows

    # -- automatic scan (opt-in) ----------------------------------------------------------
    def auto_tick(self) -> None:
        """One poll of auto-scan: show on a new readable recruitment screen, hide when it ends."""
        if not self._lock.acquire(blocking=False):
            return  # a manual scan is in progress
        try:
            frame = self.source.grab()
            if frame is None:
                return
            result = self.reader.read(frame)
            if not result.screen_found:
                if self._auto_shown_for is not None:
                    self._auto_shown_for = None
                    self.overlay.hide()
                return
            if not self._is_reliable(result) or result.tags == self._auto_shown_for:
                return  # unsure reads stay quiet in auto mode; repeats are not redrawn
            rows = self._rows_for(result)
            self._auto_shown_for = result.tags
        finally:
            self._lock.release()
        self.overlay.show(rows)

    # -- shared ---------------------------------------------------------------------------
    def _is_reliable(self, result: ScanResult) -> bool:
        return (
            len(result.detections) == EXPECTED_TAGS
            and result.min_confidence >= self.config.detection.min_confidence
        )

    def _rows_for(self, result: ScanResult) -> list[OverlayRow]:
        if not result.screen_found:
            log.info("Frame does not look like the recruitment screen")
            return [
                OverlayRow("Recruitment screen not found", "Open a recruitment slot", "warning")
            ]
        if not self._is_reliable(result):
            log.warning(
                "Unsure read: %d tags, min confidence %.2f: %s",
                len(result.detections),
                result.min_confidence,
                [(d.tag, round(d.confidence, 2)) for d in result.detections],
            )
            return [
                OverlayRow(
                    "Could not read the tags reliably", "Try again, or see the log", "warning"
                )
            ]
        self.last_tags = result.tags
        log.info("Tags: %s", ", ".join(result.tags))
        found = highlights(
            self.pool,
            result.tags,
            minutes=self.config.solver.minutes,
            min_guaranteed_stars=self.config.solver.min_guaranteed_stars,
            include_robot_one_star=self.config.solver.robot_one_star,
        )
        if not found:
            return [nothing_to_show_row()]
        return build_rows(found, self.config.overlay.max_rows)

    def _save_failure(self, frame: Any, result: ScanResult) -> None:
        """Keep the frame of an unreadable scan so detection can be improved from real cases."""
        if self.failures_dir is None:
            return
        try:
            import cv2

            self.failures_dir.mkdir(parents=True, exist_ok=True)
            stem = self.failures_dir / time.strftime("scan-%Y%m%d-%H%M%S")
            cv2.imwrite(str(stem.with_suffix(".png")), frame)
            stem.with_suffix(".txt").write_text(
                f"frame {getattr(frame, 'shape', '?')}\n"
                + "\n".join(f"{d.tag!r} {d.confidence:.2f} box={d.box}" for d in result.detections),
                encoding="utf-8",
            )
            log.warning(
                "Saved the unreadable screen to %s.png (it shows your account name; crop before sharing)",
                stem,
            )
        except Exception:
            log.exception("Could not save the failed scan")

    def toggle_overlay(self) -> None:
        self.overlay.toggle()

    def shutdown(self) -> None:
        self.overlay.close()
