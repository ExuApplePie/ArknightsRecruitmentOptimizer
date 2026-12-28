from __future__ import annotations

import sys
from typing import Any

import pytest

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
    # A 'Scanning…' acknowledgement is drawn first, then the result.
    assert [r[0].heading for r in overlay.shown][0] == "Scanning…"
    assert overlay.shown[-1] == rows and len(overlay.shown) == 2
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
    assert [r.kind for r in rows] == ["info", "seen"]
    assert rows[1].heading == "Saw: Melee  ·  DPS  ·  Guard  ·  Vanguard  ·  Starter"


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


def test_auto_scan_keeps_the_last_answer_up_when_the_screen_goes_away(pool: RecruitPool) -> None:
    app, overlay = make_auto_app(pool, [GOOD, NO_SCREEN, NO_SCREEN])
    assert app.auto_tick() == "shown"
    assert app.auto_tick() == "hidden"  # the screen went away ...
    assert app.auto_tick() == "none"
    assert overlay.hidden == 0  # ... but the card stays, so it does not look like a quit
    assert len(overlay.shown) == 1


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


def _cursor_app(cursor, tmp_path):  # type: ignore[no-untyped-def]
    import numpy as np

    from arknights_recruit.pool import load_pool

    shown: list[list[OverlayRow]] = []

    class Src:
        def grab(self):  # type: ignore[no-untyped-def]
            return np.zeros((1440, 2560, 3), np.uint8)

        def cursor_position(self):  # type: ignore[no-untyped-def]
            return cursor

    class Reader:
        def read(self, frame):  # type: ignore[no-untyped-def]
            return ScanResult((TagDetection("?", 0.0, (803, 719, 261, 87)),), screen_found=True)

    class Overlay:
        def show(self, rows) -> None:  # type: ignore[no-untyped-def]
            shown.append(rows)

        def hide(self) -> None: ...
        def toggle(self) -> None: ...
        def close(self) -> None: ...

    return RecruitApp(load_pool(), Config(), Src(), Reader(), Overlay(), tmp_path), shown


def test_cursor_over_a_tag_asks_the_user_to_move_the_mouse(tmp_path) -> None:  # type: ignore[no-untyped-def]
    app, shown = _cursor_app((850, 700), tmp_path)  # tip just above the first button
    app.scan()
    assert shown[-1][0].heading == "Mouse is covering a tag"
    assert not list(tmp_path.glob("scan-*"))  # nothing useful to learn from, so nothing saved


def test_unreadable_scan_without_cursor_keeps_the_generic_message(tmp_path) -> None:  # type: ignore[no-untyped-def]
    app, shown = _cursor_app((2000, 1300), tmp_path)
    app.scan()
    assert shown[-1][0].heading == "Could not read the tags reliably"
    assert len(list(tmp_path.glob("scan-*.png"))) == 1


def test_elemental_is_in_the_fixed_vocabulary() -> None:
    from arknights_recruit.vision.tags import ALL_TAGS

    assert "Elemental" in ALL_TAGS


def test_seen_row_marks_doubtful_and_unreadable_tags() -> None:
    from arknights_recruit.rows import seen_row

    row = seen_row(
        (
            TagDetection("Medic", 0.9, (0, 0, 1, 1)),
            TagDetection("Ranged", 0.3, (0, 0, 1, 1)),
            TagDetection("?", 0.0, (0, 0, 1, 1)),
        ),
        0.6,
    )
    assert row.kind == "seen"
    assert row.heading == "Saw: Medic  ·  Ranged?  ·  ?"


def test_unreliable_scan_is_retried_and_readings_are_merged(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from arknights_recruit.pool import load_pool

    box = (0, 0, 1, 1)
    reads = [
        ScanResult(
            tuple(
                TagDetection(t, c, box)
                for t, c in [("Medic", 1.0), ("?", 0.0)] * 2 + [("AoE", 1.0)]
            ),
            True,
        ),
        ScanResult(
            tuple(
                TagDetection(t, c, box)
                for t, c in [("Guard", 0.3), ("Healing", 1.0)] * 2 + [("AoE", 1.0)]
            ),
            True,
        ),
    ]
    calls = {"n": 0}

    class Src:
        def grab(self):  # type: ignore[no-untyped-def]
            return np.zeros((100, 200, 3), np.uint8)

    class Reader:
        def read(self, frame):  # type: ignore[no-untyped-def]
            calls["n"] += 1
            return reads[min(calls["n"] - 1, 1)]

    class Overlay:
        def show(self, rows) -> None:  # type: ignore[no-untyped-def]
            pass

        def hide(self) -> None: ...
        def toggle(self) -> None: ...
        def close(self) -> None: ...

    app = RecruitApp(load_pool(), Config(), Src(), Reader(), Overlay(), tmp_path, retry_delay=0)
    rows = app.scan()
    assert calls["n"] == 2  # reliable after the merge, so no third look
    assert app.last_tags == ("Medic", "Healing", "Medic", "Healing", "AoE")
    assert not list(tmp_path.glob("scan-*"))
    assert rows[-1].kind == "seen"


def test_operators_are_grouped_by_rarity_highest_first() -> None:
    from arknights_recruit.models import Operator
    from arknights_recruit.solver import format_operators_by_rarity

    def op(name: str, rarity: int) -> Operator:
        return Operator(name.lower(), name, rarity, frozenset())

    ops = [op("Lava", 4), op("Saria", 6), op("Ptilopsis", 5), op("Hoshiguma", 6), op("Orchid", 4)]
    assert format_operators_by_rarity(ops) == "6★ Hoshiguma, Saria\n5★ Ptilopsis\n4★ Lava, Orchid"
    # The limit keeps the highest rarities and notes what was left out.
    assert format_operators_by_rarity(ops, 3) == "6★ Hoshiguma, Saria\n5★ Ptilopsis +2 more"


def test_rows_show_every_operator_by_default(pool: RecruitPool) -> None:
    for row in build_rows(highlights(pool, ["Top Operator", "Healing"]), max_rows=8):
        assert "more" not in row.detail


@pytest.mark.skipif(sys.platform != "win32", reason="the overlay module needs Windows")
def test_guaranteed_five_and_six_star_rows_get_highlight_styling() -> None:
    from arknights_recruit.overlay.tk_overlay import BADGES, HIGHLIGHT_BACKGROUND

    assert set(HIGHLIGHT_BACKGROUND) == set(BADGES) == {"star-5", "star-6"}


def test_scanning_acknowledgement_is_drawn_before_the_screen_is_captured() -> None:
    """The first visible feedback must not wait for capture, reading or solving."""
    events: list[str] = []

    class Source:
        def grab(self):  # type: ignore[no-untyped-def]
            events.append("grab")
            return None

    class Overlay:
        def show(self, rows) -> None:  # type: ignore[no-untyped-def]
            events.append("show:" + rows[0].heading)

        def hide(self) -> None: ...
        def toggle(self) -> None: ...
        def close(self) -> None: ...

    from arknights_recruit.pool import load_pool

    RecruitApp(load_pool(), Config(), Source(), FakeReader(ScanResult((), False)), Overlay()).scan()
    assert events[:2] == ["show:Scanning…", "grab"]


def test_one_star_only_rows_say_so(pool: RecruitPool) -> None:
    rows = build_rows(highlights(pool, ["Elemental", "Healing"]), max_rows=5)
    row = next(r for r in rows if r.heading.startswith("Elemental"))
    assert (
        row.kind == "robot" and "1★ only" in row.heading and "3:10:00" in row.heading
    )  # longest 1★ time here


def test_a_failing_scan_replaces_the_scanning_card(
    pool: RecruitPool, caplog: pytest.LogCaptureFixture
) -> None:
    class BrokenSource(FakeSource):
        def grab(self) -> Any | None:
            raise OSError("capture failed")

    app, overlay = make_app(pool, BrokenSource(), ScanResult((), screen_found=False))
    rows = app.scan()
    assert rows[0].heading == "Scan failed" and rows[0].kind == "warning"
    assert overlay.shown[-1] == rows
    assert "capture failed" in caplog.text
    assert app.scan()[0].heading == "Scan failed"  # the lock was released


class ChangingReader:
    """Returns whatever `result` currently is; tests change it between looks."""

    def __init__(self, result: ScanResult) -> None:
        self.result = result

    def read(self, frame: Any) -> ScanResult:
        return self.result


def read_of(tags: list[str], confidence: float = 0.95) -> ScanResult:
    return ScanResult(detections(tags, confidence), screen_found=True)


def watching_app(pool: RecruitPool) -> tuple[RecruitApp, FakeOverlay, ChangingReader]:
    reader, overlay = ChangingReader(read_of(FIVE)), FakeOverlay()
    app = RecruitApp(pool, Config(), FakeSource(), reader, overlay, retries=0)
    assert app.auto_tick() == "shown"
    return app, overlay, reader


def test_watch_redraws_its_answer_after_a_manual_scan_showed_something_else(
    pool: RecruitPool,
) -> None:
    app, overlay, reader = watching_app(pool)
    answer = overlay.shown[-1]
    reader.result = read_of(FIVE, 0.1)
    app.scan()
    assert overlay.shown[-1] != answer
    reader.result = read_of(FIVE)
    assert app.auto_tick() == "shown"
    assert overlay.shown[-1] == answer


def test_watch_drops_old_advice_when_new_tags_will_not_read(pool: RecruitPool) -> None:
    app, overlay, reader = watching_app(pool)
    shown = len(overlay.shown)
    new_tags = ["Guard", "Sniper", "Melee", "DPS", "AoE"]
    half_read = detections(new_tags[:2]) + detections(new_tags[2:], 0.1)
    reader.result = ScanResult(half_read, screen_found=True)
    assert [app.auto_tick(), app.auto_tick()] == ["unsure", "unsure"]
    assert len(overlay.shown) == shown  # a momentary bad read changes nothing
    app.auto_tick()
    assert overlay.shown[-1][0].heading == "Could not read the tags reliably"
    reader.result = read_of(FIVE)
    assert app.auto_tick() == "shown"  # the earlier screen coming back is drawn again


def test_watch_keeps_its_answer_through_dusty_reads_of_the_same_screen(pool: RecruitPool) -> None:
    app, overlay, reader = watching_app(pool)
    shown = len(overlay.shown)
    dusty = detections(FIVE[:4]) + detections(["?"], 0.0)
    reader.result = ScanResult(dusty, screen_found=True)
    for _ in range(6):
        assert app.auto_tick() == "unsure"
    assert len(overlay.shown) == shown


@pytest.mark.parametrize(
    "seen",
    [detections(FIVE[:4]), detections(FIVE[1:]), detections(FIVE, 0.1)],
    ids=["last-button-missed", "first-button-missed", "nothing-clear"],
)
def test_watch_keeps_its_answer_when_nothing_read_contradicts_it(
    pool: RecruitPool, seen: tuple[TagDetection, ...]
) -> None:
    app, overlay, reader = watching_app(pool)
    shown = len(overlay.shown)
    reader.result = ScanResult(seen, screen_found=True)
    for _ in range(6):
        assert app.auto_tick() == "unsure"
    assert len(overlay.shown) == shown


def test_watch_does_not_redraw_the_answer_a_manual_scan_just_showed(pool: RecruitPool) -> None:
    app, overlay, _ = watching_app(pool)
    app.scan()
    shown = len(overlay.shown)
    assert app.auto_tick() == "same"
    assert len(overlay.shown) == shown
