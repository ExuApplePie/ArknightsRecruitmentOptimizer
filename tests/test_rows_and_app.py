from __future__ import annotations

from typing import Any

from arknights_recruit.app import RecruitApp
from arknights_recruit.config import Config
from arknights_recruit.models import OverlayRow, RecruitPool, ScanResult, TagDetection
from arknights_recruit.rows import build_rows
from arknights_recruit.solver import highlights


def detections(tags: list[str], confidence: float = 0.95) -> tuple[TagDetection, ...]:
    return tuple(TagDetection(t, confidence, (i * 10, 0, 9, 9)) for i, t in enumerate(tags))


_FRAME = object()


class FakeSource:
    def __init__(self, frame: Any | None = _FRAME) -> None:
        self.frame = frame

    def grab(self) -> Any | None:
        return self.frame


class FakeReader:
    def __init__(self, result: ScanResult) -> None:
        self.result = result

    def read(self, frame: Any) -> ScanResult:
        return self.result


class FakeOverlay:
    def __init__(self) -> None:
        self.shown: list[list[OverlayRow]] = []
        self.toggled = 0
        self.hidden = 0
        self.closed = False

    def show(self, rows: list[OverlayRow]) -> None:
        self.shown.append(rows)

    def hide(self) -> None:
        self.hidden += 1

    def toggle(self) -> None:
        self.toggled += 1

    def close(self) -> None:
        self.closed = True


def make_app(
    pool: RecruitPool, source: FakeSource, result: ScanResult
) -> tuple[RecruitApp, FakeOverlay]:
    overlay = FakeOverlay()
    return RecruitApp(pool, Config(), source, FakeReader(result), overlay), overlay


FIVE = ["Top Operator", "Robot", "Healing", "Defender", "Starter"]


def test_rows_are_truncated_with_a_note(pool: RecruitPool) -> None:
    found = highlights(pool, ["Top Operator", "Healing", "Defender", "Robot"])
    assert len(found) > 2
    rows = build_rows(found, max_rows=2)
    assert len(rows) == 3
    assert rows[-1].kind == "info" and rows[-1].heading.startswith("+")


def test_long_operator_lists_are_shortened(pool: RecruitPool) -> None:
    rows = build_rows(highlights(pool, ["Top Operator"]), max_rows=5, max_names=1)
    assert "+1 more" in rows[0].detail


def test_robot_rows_state_the_time_limit(pool: RecruitPool) -> None:
    rows = build_rows(highlights(pool, ["Robot"]), max_rows=5)
    assert rows[0].kind == "robot"
    assert "or less" in rows[0].heading


def test_scan_shows_highlights(pool: RecruitPool) -> None:
    app, overlay = make_app(pool, FakeSource(), ScanResult(detections(FIVE), True))
    rows = app.scan()
    assert rows and rows[0].kind == "star-6"
    assert overlay.shown == [rows]
    assert app.last_tags == tuple(FIVE)


def test_scan_reports_missing_window(pool: RecruitPool) -> None:
    app, overlay = make_app(pool, FakeSource(None), ScanResult((), False))
    rows = app.scan()
    assert rows[0].kind == "warning" and "window" in rows[0].heading.lower()
    assert overlay.shown


def test_scan_reports_wrong_screen(pool: RecruitPool) -> None:
    app, _ = make_app(pool, FakeSource(), ScanResult((), False))
    assert "recruitment screen" in app.scan()[0].heading.lower()


def test_scan_refuses_to_guess_on_low_confidence(pool: RecruitPool) -> None:
    app, _ = make_app(pool, FakeSource(), ScanResult(detections(FIVE, 0.2), True))
    rows = app.scan()
    assert rows[0].kind == "warning"
    assert app.last_tags == ()  # a bad read is never trusted


def test_scan_refuses_when_not_five_tags(pool: RecruitPool) -> None:
    app, _ = make_app(pool, FakeSource(), ScanResult(detections(FIVE[:4]), True))
    assert app.scan()[0].kind == "warning"


def test_scan_with_nothing_worth_showing(pool: RecruitPool) -> None:
    app, _ = make_app(
        pool,
        FakeSource(),
        ScanResult(detections(["Melee", "DPS", "Guard", "Vanguard", "Starter"]), True),
    )
    rows = app.scan()
    assert len(rows) == 1 and rows[0].kind == "info"


def test_toggle_and_shutdown_reach_the_overlay(pool: RecruitPool) -> None:
    app, overlay = make_app(pool, FakeSource(), ScanResult((), False))
    app.toggle_overlay()
    app.shutdown()
    assert overlay.toggled == 1 and overlay.closed


class SequenceReader:
    """Returns a different scan result on each call, like the screen changing over time."""

    def __init__(self, results: list[ScanResult]) -> None:
        self.results = list(results)

    def read(self, frame: Any) -> ScanResult:
        return self.results.pop(0)


def make_auto_app(pool: RecruitPool, results: list[ScanResult]) -> tuple[RecruitApp, FakeOverlay]:
    overlay = FakeOverlay()
    return RecruitApp(pool, Config(), FakeSource(), SequenceReader(results), overlay), overlay


GOOD = ScanResult(detections(FIVE), True)
OTHER = ScanResult(detections(["Guard", "Medic", "Melee", "Ranged", "DPS"]), True)
NO_SCREEN = ScanResult((), False)


def test_auto_scan_shows_once_per_new_screen(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD, GOOD, GOOD])
    for _ in range(3):
        app.auto_tick()
    assert len(overlay.shown) == 1  # repeats of the same tags are not redrawn


def test_auto_scan_redraws_when_tags_change(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD, OTHER])
    app.auto_tick()
    app.auto_tick()
    assert len(overlay.shown) == 2


def test_auto_scan_hides_when_the_screen_goes_away(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD, NO_SCREEN, NO_SCREEN])
    app.auto_tick()
    app.auto_tick()
    app.auto_tick()
    assert overlay.hidden == 1  # hidden once, not on every poll


def test_auto_scan_stays_quiet_on_unsure_reads(pool: RecruitPool) -> None:
    unsure = ScanResult(detections(FIVE, 0.1), True)
    app, overlay = make_auto_app(pool, [unsure])
    app.auto_tick()
    assert overlay.shown == []


def test_auto_scan_shows_the_same_tags_again_after_leaving_the_screen(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD, NO_SCREEN, GOOD])
    for _ in range(3):
        app.auto_tick()
    assert len(overlay.shown) == 2


def test_auto_scan_skips_when_a_manual_scan_holds_the_lock(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD])
    with app._lock:
        app.auto_tick()
    assert overlay.shown == []


def test_unreadable_scan_is_saved_when_a_directory_is_given(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from arknights_recruit.models import ScanResult, TagDetection

    class Src:
        def grab(self):  # type: ignore[no-untyped-def]
            return np.zeros((100, 200, 3), np.uint8)

    class Reader:
        def read(self, frame):  # type: ignore[no-untyped-def]
            return ScanResult((TagDetection("?", 0.0, (0, 0, 1, 1)),), screen_found=True)

    class Overlay:
        def show(self, rows) -> None:  # type: ignore[no-untyped-def]
            pass

        def hide(self) -> None: ...
        def toggle(self) -> None: ...
        def close(self) -> None: ...

    from arknights_recruit.app import RecruitApp
    from arknights_recruit.config import Config
    from arknights_recruit.pool import load_pool

    app = RecruitApp(load_pool(), Config(), Src(), Reader(), Overlay(), tmp_path)
    app.scan()
    assert len(list(tmp_path.glob("scan-*.png"))) == 1
    assert "'?'" in next(tmp_path.glob("scan-*.txt")).read_text()
