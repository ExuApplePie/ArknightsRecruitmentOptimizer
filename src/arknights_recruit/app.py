"""Wires capture -> tag reading -> solving -> overlay, independent of how each is implemented."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from .config import Config
from .geometry import cursor_covers
from .models import OverlayRow, RecruitPool, ScanResult, TagDetection
from .rows import build_rows, nothing_to_show_row, seen_row
from .solver import highlights
from .watch import MAX_ATTEMPTS, OFFSCREEN_TICK, ChangeWatcher, signature

log = logging.getLogger(__name__)

RETRIES = 2  # extra looks at a fresh frame when a scan is unreliable (the dust drifts)
RETRY_DELAY = 0.25  # seconds between looks


class FrameSource(Protocol):
    def grab(self) -> Any | None:
        """A BGR image (numpy array) of the game window, or None if it is not available."""

    # Optional, used by watch mode when present:
    #   grab_strip() -> a small BGR image of just the strip holding the tag buttons (about a
    #   third of the cost of grab()), or None if the game window is not there.
    #   cursor_position() -> the mouse position in the last grabbed frame, or None.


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
        retries: int = RETRIES,
        retry_delay: float = RETRY_DELAY,
    ) -> None:
        self.pool = pool
        self.config = config
        self.source = source
        self.reader = reader
        self.overlay = overlay
        self.failures_dir = failures_dir
        self.retries = retries
        self.retry_delay = retry_delay
        self._lock = threading.Lock()
        self.last_tags: tuple[str, ...] = ()
        self._auto_shown_for: tuple[str, ...] | None = None
        self._watch_stop: threading.Event | None = None
        self._blocked_notice = False  # the 'move the mouse' card is up (watch mode)
        self._answer_up: tuple[str, ...] | None = None  # tags whose advice is on the overlay
        self._unsure_reads = 0  # consecutive watch reads that contradict that advice
        self._watch_guard = threading.Lock()
        self._watch_thread: threading.Thread | None = None

    # -- manual scan (hotkey) -------------------------------------------------------------
    def scan(self) -> list[OverlayRow]:
        started = time.perf_counter()
        # Instant acknowledgement: the user should see the key press did something right away.
        self.overlay.show([OverlayRow("Scanning…", "Reading the recruitment tags", "info")])
        frame, result, grabbed = None, None, started
        try:
            with self._lock:
                frame = self.source.grab()
                grabbed = time.perf_counter()
                if frame is None:
                    log.warning(
                        "Game window not found (pattern %r)", self.config.window.title_regex
                    )
                    rows = [OverlayRow("Game window not found", "Is Arknights open?", "warning")]
                else:
                    frame, result = self._read_with_retries(frame)
                    if self._cursor_in_the_way(frame, result):
                        log.warning(
                            "The mouse cursor is covering a tag; asking the user to move it"
                        )
                        rows = [
                            OverlayRow(
                                "Mouse is covering a tag", "Move the mouse, then rescan", "warning"
                            ),
                            self._seen(result),
                        ]
                    else:
                        rows = self._rows_for(result)
                        if result.screen_found and not self._is_reliable(result):
                            self._save_failure(frame, result)
        except Exception:
            # Without this the "Scanning…" card would stay up and the error would miss the log.
            log.exception("Scan failed")
            rows = [OverlayRow("Scan failed", "Try again, or see the log", "warning")]
        done = time.perf_counter()
        # This card replaces whatever watch mode drew, so it must draw its own answer again.
        self._auto_shown_for, self._blocked_notice, self._unsure_reads = None, False, 0
        self._answer_up = None
        if rows[0].kind != "warning" and result is not None and self._is_reliable(result):
            self._answer_up = result.tags
        self.overlay.show(rows)
        log.info(
            "Scan took %.0f ms (capture %.0f, read and solve %.0f)",
            (done - started) * 1000,
            (grabbed - started) * 1000 if frame is not None else 0,
            (done - grabbed) * 1000 if frame is not None else 0,
        )
        return rows

    # -- watch mode -----------------------------------------------------------------------
    @property
    def watching(self) -> bool:
        return self._watch_stop is not None and not self._watch_stop.is_set()

    def toggle_watching(self) -> bool:
        """Start watching if it is off, stop if it is on. Returns whether it is now on."""
        if self.watching:
            self.stop_watching()
            return False
        self.start_watching()
        return True

    def start_watching(self, warnings: Sequence[OverlayRow] = ()) -> None:
        """Read the recruitment screen by itself whenever it appears or its tags change.

        `warnings` are shown on the same card as the "Watching" message.
        """
        with self._watch_guard:
            if self.watching:
                return
            self._watch_stop = stop = threading.Event()
            self._auto_shown_for = None  # show the current screen again, even with the same tags
            keys = self.config.hotkeys
            self._answer_up = None
            # Drawn before the thread starts, so its first answer cannot be overwritten by this.
            self.overlay.show(
                [
                    OverlayRow(
                        "Watching for the recruitment screen",
                        f"Open a recruitment slot and the tags are read by themselves. "
                        f"Press {keys.toggle_watch} to stop.",
                        "info",
                    ),
                    *warnings,
                ]
            )
            self._watch_thread = threading.Thread(
                target=self._watch_loop, args=(stop,), name="watch", daemon=True
            )
            self._watch_thread.start()

    def stop_watching_quietly(self) -> None:
        with self._watch_guard:
            if self._watch_stop is not None:
                self._watch_stop.set()
                self._watch_stop = None
            thread = self._watch_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)  # it wakes at once (the wait is an Event), so this is short

    def stop_watching(self) -> None:
        self.stop_watching_quietly()
        self._answer_up = None
        keys = self.config.hotkeys
        self.overlay.show(
            [
                OverlayRow(
                    "Stopped watching",
                    f"Press {keys.scan} to scan once, or {keys.toggle_watch} to watch again.",
                    "info",
                )
            ]
        )

    def _watch_loop(self, stop: threading.Event) -> None:
        watcher = ChangeWatcher(self.config.detection.auto_scan_interval_seconds)
        log.info("Watching for the recruitment screen")
        while not stop.is_set():
            try:
                delay = self.watch_step(watcher, time.monotonic())
            except Exception:
                log.exception("Watch check failed")
                delay = 1.0
            stop.wait(delay)  # sleeps; no busy loop
        log.info("Stopped watching")

    def watch_step(self, watcher: ChangeWatcher, now: float) -> float:
        """One check: look at the cheap strip, read the screen only if it changed. Returns the
        number of seconds to sleep before the next check."""
        grab_strip = getattr(self.source, "grab_strip", None)
        if not callable(grab_strip):  # a source without the cheap strip: poll the whole screen
            self.auto_tick()
            return self.config.detection.auto_scan_interval_seconds
        strip = grab_strip()
        if strip is None:  # the game window is gone
            self._auto_shown_for = None
            watcher.reset()
            return OFFSCREEN_TICK
        step = watcher.observe(signature(strip), now)
        if step.read:
            watcher.read_finished(self.auto_tick())
        return step.delay

    def auto_tick(self) -> str:
        """Read the whole screen once and update the overlay if something new is showing.

        Returns how it went: "shown" (new tags drawn), "same" (nothing new), "unsure", "hidden"
        (the recruitment screen is gone), "none" (no window or no recruitment screen) or "busy"
        (a manual scan holds the lock).
        """
        if not self._lock.acquire(blocking=False):
            return "busy"
        try:
            frame = self.source.grab()
            if frame is None:
                return "none"
            result = self.reader.read(frame)
            if not result.screen_found:
                # Leave the last answer up: it vanishing looked like the program had quit.
                # Forgetting the tags means the next recruitment screen is shown even if it is
                # the same set again.
                had_card = self._auto_shown_for is not None or self._blocked_notice
                self._auto_shown_for, self._blocked_notice = None, False
                return "hidden" if had_card else "none"
            if self._is_reliable(result) or self._cursor_in_the_way(frame, result):
                self._unsure_reads = 0
            if not self._is_reliable(result):
                if not self._cursor_in_the_way(frame, result):
                    if not self._contradicts_answer(result):
                        self._unsure_reads = 0
                        return "unsure"  # quiet: the next look usually reads it
                    self._unsure_reads += 1
                    if self._unsure_reads < MAX_ATTEMPTS:
                        return "unsure"
                    # The advice on screen belongs to other tags and these will not read.
                    self._auto_shown_for, self._answer_up = None, None
                    self._unsure_reads = 0
                    self.overlay.show(
                        [
                            OverlayRow(
                                "Could not read the tags reliably",
                                f"Press {self.config.hotkeys.scan} to scan again",
                                "warning",
                            ),
                            self._seen(result),
                        ]
                    )
                    return "unsure"
                if self._auto_shown_for is not None and not self._blocked_notice:
                    # The answer for this screen is already up and the mouse has merely moved
                    # over a tag. Keep the answer; only a screen with no answer yet needs the
                    # "move the mouse" card.
                    return "same"
                # The mouse covers a tag. Say so once and keep looking by itself (the watcher
                # re-reads whenever the mouse moves); no key press is needed.
                if self._blocked_notice:
                    return "blocked"
                self._blocked_notice, self._answer_up = True, None
                rows = [
                    OverlayRow("Mouse is covering a tag", "Move the mouse off the tags", "warning"),
                    self._seen(result),
                ]
                outcome = "blocked"
            elif result.tags == self._auto_shown_for and not self._blocked_notice:
                return "same"  # repeats are not redrawn
            else:
                self._blocked_notice = False
                rows = self._rows_for(result)
                self._auto_shown_for = self._answer_up = result.tags
                outcome = "shown"
        finally:
            self._lock.release()
        self.overlay.show(rows)
        return outcome

    def _contradicts_answer(self, result: ScanResult) -> bool:
        """Whether an unsure read shows that the advice on screen is for different tags.

        A dusty read of the same screen still has its confident buttons matching the advice.
        """
        if self._answer_up is None:
            return False
        threshold = self.config.detection.min_confidence
        confident = [
            (i, d.tag) for i, d in enumerate(result.detections) if d.confidence >= threshold
        ]
        if not confident or len(result.detections) != len(self._answer_up):
            return True
        return any(self._answer_up[i] != tag for i, tag in confident)

    def _cursor_in_the_way(self, frame: Any, result: ScanResult) -> bool:
        """An unreliable read of a found recruitment screen with the cursor over a tag button."""
        if not result.screen_found or self._is_reliable(result):
            return False
        position = getattr(self.source, "cursor_position", None)
        cursor = position() if callable(position) else None
        if cursor is None:
            return False
        return cursor_covers(cursor, [d.box for d in result.detections], int(frame.shape[0]))

    # -- shared ---------------------------------------------------------------------------
    def _is_reliable(self, result: ScanResult) -> bool:
        return result.is_reliable(self.config.detection.min_confidence)

    def _read_with_retries(self, frame: Any) -> tuple[Any, ScanResult]:
        """Read `frame`; while the read is unreliable, look again at fresh frames and keep the
        best reading of each button. Drifting dust rarely ruins the same button twice."""
        result = self.reader.read(frame)
        for attempt in range(self.retries):
            if (
                not result.screen_found
                or self._is_reliable(result)
                or self._cursor_in_the_way(frame, result)
            ):
                break
            time.sleep(self.retry_delay)
            fresh = self.source.grab()
            if fresh is None:
                break
            log.info("Unsure read; looking again (%d/%d)", attempt + 1, self.retries)
            frame = fresh
            result = _best_of(result, self.reader.read(frame))
        return frame, result

    def _seen(self, result: ScanResult) -> OverlayRow:
        return seen_row(result.detections, self.config.detection.min_confidence)

    def _rows_for(self, result: ScanResult) -> list[OverlayRow]:
        """The overlay rows for a scan: the outcome, then a small list of the tags seen."""
        rows = self._outcome_rows(result)
        if result.screen_found and result.detections:
            rows.append(self._seen(result))
        return rows

    def _outcome_rows(self, result: ScanResult) -> list[OverlayRow]:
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
            return [nothing_to_show_row(self.config.solver.robot_one_star)]
        return build_rows(found, self.config.overlay.max_rows)

    def _save_failure(self, frame: Any, result: ScanResult) -> None:
        """Keep the frame of an unreadable scan so detection can be improved from real cases."""
        if self.failures_dir is None:
            return
        try:
            from .vision.images import write_image

            self.failures_dir.mkdir(parents=True, exist_ok=True)
            stem = self.failures_dir / time.strftime("scan-%Y%m%d-%H%M%S")
            write_image(stem.with_suffix(".png"), frame)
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
        self.stop_watching_quietly()
        self.overlay.close()


def _best_of(old: ScanResult, new: ScanResult) -> ScanResult:
    """Per button, the more confident of two readings of the same screen."""
    if not new.screen_found or len(old.detections) != len(new.detections):
        return new
    merged: list[TagDetection] = [
        n if n.confidence > o.confidence else o
        for o, n in zip(old.detections, new.detections, strict=True)
    ]
    return ScanResult(tuple(merged), screen_found=True)
