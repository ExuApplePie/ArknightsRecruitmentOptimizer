"""Wires capture -> tag reading -> solving -> overlay, independent of how each is implemented."""

from __future__ import annotations

import logging
import threading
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
    def toggle(self) -> None: ...
    def close(self) -> None: ...


class RecruitApp:
    """Owns one scan -> solve -> display cycle. Safe to trigger from any thread."""

    def __init__(
        self,
        pool: RecruitPool,
        config: Config,
        source: FrameSource,
        reader: TagReader,
        overlay: OverlayView,
    ) -> None:
        self.pool = pool
        self.config = config
        self.source = source
        self.reader = reader
        self.overlay = overlay
        self._lock = threading.Lock()
        self.last_tags: tuple[str, ...] = ()

    def scan(self) -> list[OverlayRow]:
        with self._lock:
            rows = self._scan_locked()
        self.overlay.show(rows)
        return rows

    def _scan_locked(self) -> list[OverlayRow]:
        frame = self.source.grab()
        if frame is None:
            log.warning("Game window not found (title pattern %r)", self.config.window.title_regex)
            return [
                OverlayRow("Game window not found", "Is Arknights open and visible?", "warning")
            ]

        result = self.reader.read(frame)
        if not result.screen_found:
            log.info("Frame does not look like the recruitment screen")
            return [
                OverlayRow(
                    "Recruitment screen not found", "Open a recruitment slot first", "warning"
                )
            ]
        if (
            len(result.detections) != EXPECTED_TAGS
            or result.min_confidence < self.config.detection.min_confidence
        ):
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

    def toggle_overlay(self) -> None:
        self.overlay.toggle()

    def shutdown(self) -> None:
        self.overlay.close()
