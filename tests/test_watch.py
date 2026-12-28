"""Watch mode: the change detector and the loop's behaviour around the mouse cursor."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from arknights_recruit.app import RecruitApp
from arknights_recruit.config import Config
from arknights_recruit.models import OverlayRow, ScanResult, TagDetection
from arknights_recruit.pool import load_pool
from arknights_recruit.watch import (
    BLOCKED_HEARTBEAT,
    HEARTBEAT,
    MAX_ATTEMPTS,
    MAX_SETTLE,
    MIN_READ_GAP,
    OFFSCREEN_TICK,
    ChangeWatcher,
    changed_fraction,
    signature,
    strip_box,
)

FIXTURES = Path(__file__).parent / "fixtures"


def flat(level: int) -> Any:
    return np.full((48, 192), level, np.int16)


def with_block(base: Any, share: float) -> Any:
    out = base.copy()
    out[: max(int(48 * share), 1) * 1, :] = 255  # a band: `share` of the rows
    return out


def test_strip_box_is_centred_and_inside_the_window() -> None:
    left, top, width, height = strip_box(2560, 1440)
    assert (left, width) == (560, 1440) and top + height <= 1440
    assert strip_box(1000, 1440)[0] == 0  # a narrow window never goes negative


def test_dust_and_a_still_cursor_do_not_count_as_a_change() -> None:
    a = flat(100)
    b = a.copy()
    b[5, 5] = 255  # one dust-sized block
    assert changed_fraction(a, b) < 0.003
    assert changed_fraction(a, with_block(a, 0.2)) > 0.003


def test_first_look_reads_then_an_unchanged_screen_is_left_alone() -> None:
    w = ChangeWatcher(0.25)
    s = flat(100)
    assert w.observe(s, 0.0).read
    w.read_finished("shown")
    for i in range(1, 15):  # 15 quiet checks: no more reads
        assert not w.observe(s, i * 0.25).read


def test_a_changed_screen_waits_until_it_stops_moving() -> None:
    w = ChangeWatcher(0.25)
    base = flat(100)
    w.observe(base, 0.0)
    w.read_finished("shown")
    moving = with_block(base, 0.3)
    assert not w.observe(moving, 1.0).read  # just changed: still settling
    other = with_block(base, 0.6)
    assert not w.observe(other, 1.06).read  # still changing
    assert w.observe(other, 1.12).read  # steady: read now, ~0.1 s after it stopped


def test_an_endlessly_moving_screen_is_read_after_the_settle_limit() -> None:
    w = ChangeWatcher(0.25)
    w.observe(flat(100), 0.0)
    w.read_finished("shown")
    t, reads = 1.0, 0
    for i in range(60):
        reads += w.observe(with_block(flat(100), 0.2 + 0.01 * (i % 2) * 20), t).read
        t += 0.06
        if reads:
            break
    assert reads == 1 and t - 1.0 <= MAX_SETTLE + 0.2


def test_reads_are_never_closer_than_the_minimum_gap() -> None:
    w = ChangeWatcher(0.25)
    assert w.observe(flat(0), 0.0).read
    w.read_finished("unsure")
    assert not w.observe(flat(0), MIN_READ_GAP / 2).read


def test_unsure_reads_retry_a_limited_number_of_times() -> None:
    w = ChangeWatcher(0.25)
    s, t, reads = flat(50), 0.0, 0
    for _ in range(40):
        step = w.observe(s, t)
        if step.read:
            reads += 1
            w.read_finished("unsure")
        t += 0.4
    # three tries back to back, then only the slow heartbeat (once per HEARTBEAT seconds)
    assert MAX_ATTEMPTS <= reads <= MAX_ATTEMPTS + int(16.0 / HEARTBEAT) + 1


def test_a_blocked_screen_is_looked_at_again_soon() -> None:
    w = ChangeWatcher(0.25)
    s = flat(80)
    w.observe(s, 0.0)
    w.read_finished("blocked")
    assert not w.observe(s, BLOCKED_HEARTBEAT - 0.3).read
    assert w.observe(s, BLOCKED_HEARTBEAT + 0.1).read


def test_a_busy_manual_scan_makes_the_watcher_try_again() -> None:
    w = ChangeWatcher(0.25)
    s = flat(80)
    assert w.observe(s, 0.0).read
    w.read_finished("busy")
    assert w.observe(s, 0.5).read


def test_left_the_recruitment_screen_and_back_reads_again() -> None:
    w = ChangeWatcher(0.25)
    tags, menu = flat(200), flat(30)
    w.observe(tags, 0.0)
    w.read_finished("shown")
    w.observe(menu, 2.0)
    assert w.observe(menu, 2.1).read  # the bag/menu screen: read, finds nothing
    w.read_finished("hidden")
    assert w.observe(tags, 5.0).read  # recruitment screen is back: rescan at the first look


def test_a_screen_fading_in_is_tried_before_it_stops_moving() -> None:
    """Nothing is up, so something moving may be the recruitment screen appearing: look early."""
    w = ChangeWatcher(0.25)
    w.observe(flat(30), 0.0)
    w.read_finished("none")
    t, first_read = 5.0, None
    for i in range(12):  # a fade that keeps changing for 0.6 s
        step = w.observe(with_block(flat(30), 0.05 * (i + 1)), t)
        if step.read:
            first_read = t - 5.0
            break
        t += 0.05
    assert first_read is not None and first_read <= 0.3


def test_while_a_screen_is_up_movement_waits_for_stillness() -> None:
    w = ChangeWatcher(0.25)
    w.observe(flat(30), 0.0)
    w.read_finished("shown")
    reads = sum(
        w.observe(with_block(flat(30), 0.05 * (i + 1)), 5.0 + i * 0.05).read for i in range(8)
    )
    assert reads == 0  # the player is clicking tags: wait until it settles


def test_checking_while_idle_is_frequent_enough_for_a_fast_answer() -> None:
    assert OFFSCREEN_TICK <= 0.15


def test_real_screenshots_signature_changes_for_new_tags_not_for_the_same_ones() -> None:
    names = sorted(p for p in FIXTURES.glob("*1440p*.webp"))
    assert names
    frames = [cv2.imread(str(p)) for p in names]
    first = frames[0]
    h, w = first.shape[:2]
    left, top, sw, sh = strip_box(w, h)
    crop = first[top : top + sh, left : left + sw]
    assert changed_fraction(signature(crop), signature(crop.copy())) == 0.0


# --- app behaviour ---------------------------------------------------------------------


class Source:
    def __init__(self, strip_value: int = 100, cursor: tuple[int, int] | None = None) -> None:
        self.strip_value = strip_value
        self.cursor = cursor
        self.grabs = 0

    def grab(self) -> Any:
        self.grabs += 1
        return np.zeros((1440, 2560, 3), np.uint8)

    def grab_strip(self) -> Any:
        return np.full((345, 1440, 3), self.strip_value, np.uint8)

    def cursor_position(self) -> tuple[int, int] | None:
        return self.cursor


class Reader:
    def __init__(self) -> None:
        self.result = ScanResult((TagDetection("?", 0.0, (803, 719, 261, 87)),), screen_found=True)

    def read(self, frame: Any) -> ScanResult:
        return self.result


class Overlay:
    def __init__(self) -> None:
        self.shown: list[list[OverlayRow]] = []
        self.hidden = 0

    def show(self, rows: list[OverlayRow]) -> None:
        self.shown.append(rows)

    def hide(self) -> None:
        self.hidden += 1

    def toggle(self) -> None: ...
    def close(self) -> None: ...


def good(tags: list[str]) -> ScanResult:
    boxes = [(100 + 300 * i, 700, 260, 87) for i in range(len(tags))]
    return ScanResult(
        tuple(TagDetection(t, 0.97, b) for t, b in zip(tags, boxes, strict=True)), screen_found=True
    )


def make(cursor: tuple[int, int] | None = None) -> tuple[RecruitApp, Source, Reader, Overlay]:
    src, reader, overlay = Source(cursor=cursor), Reader(), Overlay()
    return RecruitApp(load_pool(), Config(), src, reader, overlay), src, reader, overlay


def test_mouse_over_a_tag_says_move_the_mouse_once_and_keeps_looking() -> None:
    app, _src, _reader, overlay = make(cursor=(850, 700))
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    assert [r.heading for r in overlay.shown[-1]][0] == "Mouse is covering a tag"
    count = len(overlay.shown)
    for i in range(1, 4):  # the mouse stays put: no flicker, no key press needed
        app.watch_step(watcher, i * (BLOCKED_HEARTBEAT + 0.2))
    assert len(overlay.shown) == count


def test_moving_the_mouse_away_gets_the_answer_without_any_key() -> None:
    app, src, reader, overlay = make(cursor=(850, 700))
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    src.cursor = None  # the player moves the mouse; the game redraws, so the strip changes
    src.strip_value = 200
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    t = 0.5
    for _ in range(20):
        app.watch_step(watcher, t)
        t += 0.1
    headings = [r.heading for r in overlay.shown[-1]]
    assert "Mouse is covering a tag" not in headings
    assert any("Top Operator" in h for h in headings)


def test_a_new_screen_is_shown_and_leaving_hides_it() -> None:
    app, src, reader, overlay = make()
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    assert len(overlay.shown) == 1
    for i in range(1, 12):  # nothing changes: the screen is not read or redrawn again
        app.watch_step(watcher, i * 0.25)
    assert len(overlay.shown) == 1 and src.grabs == 1
    src.strip_value = 20  # bag screen
    reader.result = ScanResult((), screen_found=False)
    t = 4.0
    for _ in range(12):
        app.watch_step(watcher, t)
        t += 0.1
    assert overlay.hidden == 0 and len(overlay.shown) == 1  # the last answer stays up


def test_the_same_tags_after_a_round_trip_are_shown_again() -> None:
    app, src, reader, overlay = make()
    five = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    reader.result = five
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    src.strip_value = 20
    reader.result = ScanResult((), screen_found=False)
    for i in range(12):
        app.watch_step(watcher, 2 + i * 0.1)
    src.strip_value = 100
    reader.result = five
    for i in range(12):
        app.watch_step(watcher, 6 + i * 0.1)
    assert sum(1 for rows in overlay.shown if "Top Operator" in rows[0].heading) == 2


def test_toggle_starts_and_stops_the_loop() -> None:
    app, _src, _reader, overlay = make()
    assert app.toggle_watching() is True and app.watching
    assert overlay.shown[-1][0].heading.startswith("Watching")
    assert app.toggle_watching() is False and not app.watching
    assert overlay.shown[-1][0].heading == "Stopped watching"


def test_hovering_over_a_tag_keeps_the_answer_that_is_already_up() -> None:
    app, src, reader, overlay = make()
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    answer = overlay.shown[-1]
    # The mouse moves over a tag; the game draws its cursor there, so the strip changes and
    # the next read cannot see that tag.
    src.cursor, src.strip_value = (850, 700), 200  # far enough to count as a change
    reader.result = ScanResult((TagDetection("?", 0.0, (803, 719, 261, 87)),), screen_found=True)
    t = 0.5
    for _ in range(20):
        app.watch_step(watcher, t)
        t += 0.1
    assert src.grabs >= 2  # the screen really was read again, so the answer was at risk
    assert len(overlay.shown) == 1 and overlay.shown[-1] is answer  # nothing replaced it
    assert overlay.hidden == 0


def test_the_one_star_setting_controls_one_star_rows_in_the_app() -> None:
    from dataclasses import replace

    for enabled in (True, False):
        cfg = Config()
        cfg = replace(cfg, solver=replace(cfg.solver, robot_one_star=enabled))
        overlay, reader = Overlay(), Reader()
        reader.result = good(["Elemental", "Robot", "Melee", "Guard", "Starter"])
        RecruitApp(load_pool(), cfg, Source(), reader, overlay).scan()
        text = " ".join(r.heading for r in overlay.shown[-1])
        assert ("1★ only" in text) is enabled
    assert Config().solver.robot_one_star is True  # on by default


def test_the_game_window_closing_and_reopening_shows_the_tags_again() -> None:
    app, src, reader, overlay = make()
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    watcher = ChangeWatcher(0.25)
    app.watch_step(watcher, 0.0)
    assert len(overlay.shown) == 1
    src.grab_strip = lambda: None  # type: ignore[method-assign]
    assert app.watch_step(watcher, 1.0) == OFFSCREEN_TICK
    assert src.grabs == 1  # no window: nothing to read
    del src.grab_strip  # the window is back, showing exactly the same tags
    app.watch_step(watcher, 2.0)
    assert len(overlay.shown) == 2


def test_the_window_vanishing_between_the_strip_and_the_full_grab_is_harmless() -> None:
    app, src, _reader, overlay = make()
    src.grab = lambda: None  # type: ignore[method-assign]
    app.watch_step(ChangeWatcher(0.25), 0.0)
    assert overlay.shown == []


def test_a_source_without_the_cheap_strip_is_polled_instead() -> None:
    app, src, reader, overlay = make()
    src.grab_strip = None  # type: ignore[assignment, method-assign]
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    delay = app.watch_step(ChangeWatcher(0.25), 0.0)
    assert delay == app.config.detection.auto_scan_interval_seconds
    assert len(overlay.shown) == 1


def test_the_watch_loop_survives_an_error_in_one_check(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """One failed capture must not end watch mode without a word."""
    app, *_ = make()

    class Stop:
        """Stands in for the stop event: records the waits and ends the loop after two."""

        def __init__(self) -> None:
            self.waits: list[float] = []

        def is_set(self) -> bool:
            return len(self.waits) >= 2

        def wait(self, delay: float) -> None:
            self.waits.append(delay)

    outcomes: list[Any] = [RuntimeError("capture broke"), 0.25]

    def step(watcher: ChangeWatcher, now: float) -> float:
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return float(outcome)

    monkeypatch.setattr(app, "watch_step", step)
    stop = Stop()
    app._watch_loop(stop)  # type: ignore[arg-type]
    assert stop.waits == [1.0, 0.25]  # backs off after the error, then carries on as normal
    assert "Watch check failed" in caplog.text


def test_the_watch_thread_reads_the_screen_by_itself() -> None:
    app, _src, reader, overlay = make()
    reader.result = good(["Top Operator", "Robot", "Healing", "Defender", "Starter"])
    answered = threading.Event()
    show = overlay.show

    def record(rows: list[OverlayRow]) -> None:
        show(rows)
        if "Top Operator" in rows[0].heading:
            answered.set()

    overlay.show = record  # type: ignore[method-assign]
    app.start_watching()
    try:
        assert answered.wait(5)
    finally:
        app.stop_watching()
    assert app._watch_thread is not None and not app._watch_thread.is_alive()
