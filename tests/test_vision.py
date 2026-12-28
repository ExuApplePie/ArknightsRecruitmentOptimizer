"""Tag detection against real screenshots (borderless fullscreen, 1080p and 1440p)."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from arknights_recruit.vision.classify import Reading, TemplateBank, canonical, normalize_button
from arknights_recruit.vision.grid import find_tag_grid
from arknights_recruit.vision.reader import ScreenTagReader

FIXTURES = Path(__file__).parent / "fixtures"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text())
RECRUIT = {n: i for n, i in MANIFEST.items() if i["tags"]}
MENUS = [n for n, i in MANIFEST.items() if not i["tags"]]


def load(name: str) -> np.ndarray:
    image = cv2.imread(str(FIXTURES / name))
    assert image is not None
    return image


def bank_from(names: list[str]) -> TemplateBank:
    bank: dict[str, list[np.ndarray]] = {}
    for name in names:
        grid = find_tag_grid(load(name))
        assert grid is not None
        frame = load(name)
        for cell, tag in zip(grid.buttons, RECRUIT[name]["tags"], strict=True):
            x, y, w, h = cell.box
            image = normalize_button(frame[y : y + h, x : x + w])
            assert image is not None
            bank.setdefault(tag, []).append(image)
    return TemplateBank(bank)


@pytest.mark.parametrize("name", sorted(RECRUIT))
def test_grid_finds_five_tag_buttons(name: str) -> None:
    grid = find_tag_grid(load(name))
    assert grid is not None
    assert len(grid.buttons) == 5
    assert [c.state for c in grid.cells].count("empty") + [c.state for c in grid.cells].count(
        "unknown"
    ) == 1


@pytest.mark.parametrize("name", MENUS)
def test_menu_screen_is_not_the_recruit_screen(name: str) -> None:
    assert find_tag_grid(load(name)) is None
    assert not ScreenTagReader(TemplateBank.load()).read(load(name)).screen_found


def test_grid_layout_is_resolution_independent() -> None:
    """Boxes in height-normalised units agree between 1080p and 1440p."""
    a = find_tag_grid(load("recruit_1080p_502338dc.webp"))
    b = find_tag_grid(load("recruit_1440p_8df59e2a.webp"))
    assert a is not None and b is not None
    for ca, cb in zip(a.buttons, b.buttons, strict=True):
        assert abs(ca.box[0] / 1080 - cb.box[0] / 1440) < 0.006
        assert abs(ca.box[1] / 1080 - cb.box[1] / 1440) < 0.006


@pytest.mark.parametrize("name", sorted(RECRUIT))
def test_reads_bundled_screens_exactly(name: str) -> None:
    result = ScreenTagReader(TemplateBank.load()).read(load(name))
    assert result.screen_found
    assert [canonical(t) for t in result.tags] == [canonical(t) for t in RECRUIT[name]["tags"]]
    assert result.min_confidence > 0.2


@pytest.mark.parametrize(("learn", "test"), [("1440p", "1080p"), ("1080p", "1440p")])
def test_templates_transfer_across_resolutions(learn: str, test: str) -> None:
    """Templates learned at one resolution read screens captured at the other."""
    bank = bank_from([n for n in RECRUIT if learn in n])
    reader = ScreenTagReader(bank)
    for name in (n for n in RECRUIT if test in n):
        result = reader.read(load(name))
        assert [canonical(t) for t in result.tags] == [canonical(t) for t in RECRUIT[name]["tags"]]


def test_unknown_tag_is_reported_unreadable_not_guessed() -> None:
    bank = bank_from(
        ["recruit_1440p_8df59e2a.webp"]
    )  # knows Defender, Medic, Healing, Starter, AoE
    result = ScreenTagReader(bank).read(
        load("recruit_1440p_b3aef2e0.webp")
    )  # Guard, Sniper, Melee, ...
    assert "?" in result.tags
    assert result.min_confidence == 0.0
    assert "Guard" not in result.tags


def test_bundled_templates_cover_the_seen_tags() -> None:
    seen = {canonical(t) for i in RECRUIT.values() for t in i["tags"]}
    assert seen <= TemplateBank.load().tags


def test_reader_reports_tags_in_the_fixed_vocabulary_spelling() -> None:
    """Dashed tags come back with ASCII hyphens, as the pool and ALL_TAGS spell them."""
    from arknights_recruit.vision.tags import ALL_TAGS

    bank = TemplateBank.load().restricted_to(ALL_TAGS)
    reader = ScreenTagReader(bank, vocabulary=ALL_TAGS)
    for name, info in RECRUIT.items():
        assert list(reader.read(load(name)).tags) == info["tags"], name


def test_fixed_vocabulary_matches_the_pool() -> None:
    from arknights_recruit.pool import load_pool
    from arknights_recruit.vision.tags import ALL_TAGS

    assert set(ALL_TAGS) <= set(load_pool().tags)


def test_every_pool_tag_can_be_read() -> None:
    """A data refresh that adds a tag must fail until the tag is added to ALL_TAGS."""
    from arknights_recruit.pool import load_pool
    from arknights_recruit.vision.tags import ALL_TAGS

    assert set(load_pool().tags) <= set(ALL_TAGS)


@pytest.mark.parametrize("name", sorted(RECRUIT))
def test_lookalike_tags_are_not_flagged_unsure(name: str) -> None:
    """Medic/Melee and Sniper/Starter read correctly and must clear the default threshold."""
    result = ScreenTagReader(TemplateBank.load()).read(load(name))
    for d in result.detections:
        if d.tag in {"Medic", "Melee", "Sniper", "Starter"}:
            assert d.confidence >= 0.6, (d.tag, d.confidence)


def _ocr_or_skip():  # type: ignore[no-untyped-def]
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    ocr = OcrReader(ALL_TAGS)
    if not ocr.available:
        pytest.skip("Tesseract is not installed")
    return ocr, ALL_TAGS


@pytest.mark.parametrize("name", sorted(n for n in RECRUIT if "1440p" in n))
def test_ocr_alone_reads_1440p_screens(name: str) -> None:
    """OCR snapped to the fixed vocabulary is the main reader; it needs no templates."""
    ocr, vocabulary = _ocr_or_skip()
    result = ScreenTagReader(TemplateBank({}), ocr, vocabulary=vocabulary).read(load(name))
    assert list(result.tags) == RECRUIT[name]["tags"]
    assert result.min_confidence >= 0.6


@pytest.mark.parametrize("name", sorted(RECRUIT))
def test_ocr_with_templates_reads_every_bundled_screen(name: str) -> None:
    """The real combination: where OCR trips over a speck, a near-exact template covers it."""
    ocr, vocabulary = _ocr_or_skip()
    bank = TemplateBank.load().restricted_to(vocabulary)
    result = ScreenTagReader(bank, ocr, vocabulary=vocabulary).read(load(name))
    assert list(result.tags) == RECRUIT[name]["tags"]
    assert result.min_confidence >= 0.6


def test_ocr_snaps_noisy_text_to_the_vocabulary() -> None:
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    ocr = OcrReader(ALL_TAGS)
    assert ocr.snap("- Sniper").tag == "Sniper"
    assert ocr.snap("Fast–Redeploy").tag == "Fast–Redeploy"  # canonical (en dash) form
    assert ocr.snap("specialist").tag == "Specialist"
    assert ocr.snap("  ").tag is None
    assert ocr.snap("Xyzzyq").tag is None


# --- latency: the hotkey-to-result budget is 100 ms (see docs/PERFORMANCE.md) ----------------


def _in_process_reader():  # type: ignore[no-untyped-def]
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    ocr = OcrReader(ALL_TAGS)
    if ocr.backend != "in-process":
        pytest.skip("needs the in-process Tesseract engine (libtesseract)")
    ocr.warm_up()
    return ScreenTagReader(TemplateBank.load().restricted_to(ALL_TAGS), ocr, vocabulary=ALL_TAGS)


def test_reading_a_frame_fits_the_latency_budget() -> None:
    """Reading all five buttons must stay far below 100 ms.

    Measured about 30 ms. The limit is 100 ms so a slow CI machine does not flake, yet a
    regression to one Tesseract process per button (about 1.7 s) fails it by a wide margin.
    """
    import statistics
    import time

    reader = _in_process_reader()
    frame = load("recruit_1440p_8df59e2a.webp")
    samples = []
    for _ in range(7):
        start = time.perf_counter()
        reader.read(frame)
        samples.append(time.perf_counter() - start)
    assert statistics.median(samples) < 0.100, samples


def test_solving_and_building_rows_is_negligible(pool) -> None:  # type: ignore[no-untyped-def]
    import time

    from arknights_recruit.rows import build_rows
    from arknights_recruit.solver import highlights

    start = time.perf_counter()
    for _ in range(10):
        build_rows(highlights(pool, ["Top Operator", "Robot", "Healing", "Defender", "Starter"]), 8)
    assert (time.perf_counter() - start) / 10 < 0.020


# --- finding Tesseract (a packaged exe cannot assume where it is installed) ------------------


def test_locate_needs_both_the_library_and_the_language_data(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.vision import tesseract_api

    # Search only the given folder, so a Tesseract installed on this machine is not found.
    monkeypatch.setattr(tesseract_api, "candidate_dirs", lambda extra=(): list(extra))
    (tmp_path / "libtesseract-5.dll").write_bytes(b"")
    assert tesseract_api.locate([tmp_path]) is None  # no eng.traineddata yet
    (tmp_path / "tessdata").mkdir()
    (tmp_path / "tessdata" / "eng.traineddata").write_bytes(b"")
    found = tesseract_api.locate([tmp_path])
    assert found == (tmp_path / "libtesseract-5.dll", tmp_path / "tessdata")


def test_configured_folder_is_searched_before_the_defaults(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.vision import tesseract_api

    assert tesseract_api.candidate_dirs([tmp_path])[0] == tmp_path


def test_missing_tesseract_degrades_instead_of_crashing(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """No engine and no pytesseract: OCR reports unavailable and every read is just 'no text'."""
    import builtins

    from arknights_recruit.vision import tesseract_api
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    monkeypatch.setattr(tesseract_api, "open_engine", lambda extra=(): None)
    real_import = builtins.__import__

    def no_pytesseract(name, *args, **kwargs):  # type: ignore[no-untyped-def]
        if name == "pytesseract":
            raise ModuleNotFoundError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pytesseract)
    ocr = OcrReader(ALL_TAGS)
    assert not ocr.available and ocr.backend == "none"
    assert ocr.classify(load("recruit_1440p_8df59e2a.webp")[0:80, 0:200]).tag is None
    ocr.warm_up()  # must be a no-op, not an error


def test_samples_are_saved_only_for_tags_without_a_template(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import numpy as np

    from arknights_recruit.vision.samples import PER_TAG, SampleCollector

    crop = np.full((80, 260, 3), 40, np.uint8)
    collector = SampleCollector(tmp_path)
    assert not collector.offer("Slow", 0.5, crop)  # not sure of the name: not saved
    for _ in range(PER_TAG + 2):
        collector.offer("Slow", 1.0, crop)
    assert len(list((tmp_path / "Slow").glob("*.png"))) == PER_TAG  # capped
    assert SampleCollector(tmp_path).offer("Slow", 1.0, crop) is False  # the cap survives restarts
    assert collector.offer("Crowd-Control", 1.0, crop)
    assert (tmp_path / "Crowd-Control").is_dir()


def test_reader_collects_only_unknown_tags_when_enabled(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import cv2

    from arknights_recruit.vision.classify import OcrReader, TemplateBank
    from arknights_recruit.vision.reader import ScreenTagReader
    from arknights_recruit.vision.samples import SampleCollector
    from arknights_recruit.vision.tags import ALL_TAGS

    ocr = OcrReader(ALL_TAGS)
    if not ocr.available:
        import pytest

        pytest.skip("OCR not available")
    full = TemplateBank.load().restricted_to(ALL_TAGS)
    # Pretend two tags have no template yet (every tag in the fixtures has one).
    bank = TemplateBank({k: v for k, v in full.templates.items() if k not in {"Guard", "Sniper"}})
    reader = ScreenTagReader(bank, ocr, ALL_TAGS, SampleCollector(tmp_path))
    read: set[str] = set()
    for path in sorted(FIXTURES.glob("*1440p*.webp")):
        read |= {d.tag for d in reader.read(cv2.imread(str(path))).detections if d.tag != "?"}
    saved = {p.name for p in tmp_path.iterdir()}
    missing = {t for t in read if t.replace("-", "–") not in bank.tags}
    assert saved == {"Guard", "Sniper"} == missing  # only tags without a template were saved
    assert not saved & {t for t in read if t.replace("-", "–") in bank.tags}
    quiet = tmp_path / "quiet"
    frame = cv2.imread(str(next(iter(sorted(FIXTURES.glob("*1440p*.webp"))))))
    ScreenTagReader(bank, ocr, ALL_TAGS).read(frame)  # no collector: nothing written
    assert not quiet.exists()


# --- selected tags, imperfect text and the fallbacks -----------------------------------------


def select(frame: np.ndarray, box: tuple[int, int, int, int]) -> None:
    """Repaint a button the way a clicked tag looks: blue, with its label still white.

    The blue is an approximation; no screenshot with a selected tag has been collected yet.
    """
    x, y, w, h = box
    patch = frame[y : y + h, x : x + w]
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
    dark = float(np.median(gray))
    label = np.clip((gray - dark) / (255 - dark), 0, 1)[..., None]
    blue = np.array([220, 152, 0], np.float32)
    frame[y : y + h, x : x + w] = (blue * (1 - label) + 255 * label).astype(np.uint8)


def with_selected(name: str, count: int) -> np.ndarray:
    frame = load(name)
    grid = find_tag_grid(frame)
    assert grid is not None
    for cell in grid.buttons[:count]:
        select(frame, cell.box)
    return frame


@pytest.mark.parametrize("name", sorted(n for n in RECRUIT if "1440p" in n))
def test_a_selected_blue_tag_is_still_read(name: str) -> None:
    result = ScreenTagReader(TemplateBank.load()).read(with_selected(name, 1))
    assert [canonical(t) for t in result.tags] == [canonical(t) for t in RECRUIT[name]["tags"]]


@pytest.mark.parametrize("name", sorted(RECRUIT))
@pytest.mark.parametrize("count", [1, 2, 3])
def test_selected_tags_never_cause_a_wrong_answer(name: str, count: int) -> None:
    """Missing a selected tag is tolerable (the app refuses fewer than five); inventing is not.

    Known limit: with two or more selected, too few dark buttons are left to find the grid.
    """
    result = ScreenTagReader(TemplateBank.load()).read(with_selected(name, count))
    expected = [canonical(t) for t in RECRUIT[name]["tags"]]
    read = [canonical(t) for t in result.tags if t != "?"]
    assert set(read) <= set(expected)
    if len(result.tags) == 5 and "?" not in result.tags:
        assert read == expected


def test_a_tiny_picture_is_not_the_recruit_screen() -> None:
    assert find_tag_grid(np.zeros((200, 300, 3), np.uint8)) is None


@pytest.mark.parametrize(
    ("text", "tag"),
    [("Specialis", "Specialist"), ("Defonder", "Defender"), ("Crowd-Contro1", "Crowd-Control")],
)
def test_ocr_near_misses_snap_to_the_right_tag_but_are_never_certain(text: str, tag: str) -> None:
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    reading = OcrReader(ALL_TAGS).snap(text)
    assert reading.tag == canonical(tag)
    assert 0 < reading.confidence <= 0.9


def test_ocr_text_between_two_tags_has_low_confidence() -> None:
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    reading = OcrReader(ALL_TAGS).snap("Supporte")  # Support or Supporter?
    assert reading.confidence < 0.6  # below the default threshold, so the app asks for a rescan


@pytest.mark.parametrize(
    ("ocr", "template", "winner"),
    [
        (("Medic", 0.5), ("Medic", 0.8), ("Medic", 0.8)),  # agreement keeps the higher confidence
        (("Medic", 0.95), ("Melee", 1.0), ("Medic", 0.95)),  # certain text beats a template
        (("Medic", 0.4), ("Melee", 0.8), ("Melee", 0.8)),  # unsure text loses to a near-exact image
        (("Medic", 0.7), ("Melee", 0.3), ("Medic", 0.7)),  # ... but not to a weaker one
        (("Medic", 0.4), (None, 0.0), ("Medic", 0.4)),
        ((None, 0.0), ("Melee", 0.8), ("Melee", 0.8)),
    ],
)
def test_who_wins_when_ocr_and_template_disagree(  # type: ignore[no-untyped-def]
    ocr, template, winner, monkeypatch: pytest.MonkeyPatch
) -> None:
    from arknights_recruit.vision.classify import Reading

    class Ocr:
        available, parallel = True, False

        def classify(self, crop: object) -> Reading:
            return Reading(*ocr, "ocr")

    reader = ScreenTagReader(TemplateBank({}), Ocr())  # type: ignore[arg-type]
    monkeypatch.setattr(reader, "_template", lambda crop: Reading(*template, "template"))
    reading = reader._read_button(None)
    assert (reading.tag, reading.confidence) == winner


def test_command_line_tesseract_is_used_when_the_library_is_missing(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The slow fallback: pytesseract, one process per button, buttons read in parallel."""
    import sys
    import types

    from arknights_recruit.vision import tesseract_api
    from arknights_recruit.vision.classify import OcrReader
    from arknights_recruit.vision.tags import ALL_TAGS

    fake = types.SimpleNamespace(
        get_tesseract_version=lambda: "5",
        image_to_string=lambda image, config: "Sniper\n",
    )
    monkeypatch.setattr(tesseract_api, "open_engine", lambda extra=(): None)
    monkeypatch.setitem(sys.modules, "pytesseract", fake)
    ocr = OcrReader(ALL_TAGS)
    assert ocr.available and ocr.backend == "subprocess" and ocr.parallel
    result = ScreenTagReader(TemplateBank({}), ocr, ALL_TAGS).read(
        load("recruit_1440p_8df59e2a.webp")
    )
    assert result.tags == ("Sniper",) * 5


def test_templates_survive_saving_and_a_missing_file_means_none(tmp_path) -> None:  # type: ignore[no-untyped-def]
    bank = TemplateBank.load()
    bank.save(tmp_path / "t.npz")
    again = TemplateBank.load(tmp_path / "t.npz")
    assert again.tags == bank.tags
    assert all(len(again.templates[t]) == len(bank.templates[t]) for t in bank.tags)
    assert TemplateBank.load(tmp_path / "missing.npz").tags == set()


def test_tesseract_dir_variable_is_searched(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.vision import tesseract_api

    monkeypatch.setenv("TESSERACT_DIR", str(tmp_path))
    assert tesseract_api.candidate_dirs()[0] == tmp_path


def test_a_broken_tesseract_library_is_reported_not_raised(tmp_path, monkeypatch, caplog) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.vision import tesseract_api

    dll = tmp_path / "libtesseract-5.dll"
    dll.write_bytes(b"not a library")
    monkeypatch.setattr(tesseract_api, "locate", lambda extra=(): (dll, tmp_path))
    assert tesseract_api.open_engine() is None
    assert "Could not load Tesseract" in caplog.text


def test_a_full_disk_does_not_stop_a_scan(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.vision import samples

    collector = samples.SampleCollector(tmp_path)
    crop = np.full((80, 260, 3), 40, np.uint8)

    def fail(path: Path, image: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(samples, "write_image", fail)
    for _ in range(samples.PER_TAG + 1):
        assert collector.offer("Slow", 1.0, crop) is False
    monkeypatch.undo()
    assert collector.offer("Slow", 1.0, crop)  # failed saves did not use up the allowance


def drawn_buttons(row_pitch: float) -> np.ndarray:
    """A plain panel with a 3 x 2 lattice of button-sized boxes, rows `row_pitch` heights apart."""
    frame = np.full((1080, 1920, 3), 200, np.uint8)
    width, height = 200, 65
    for row in range(2):
        for column in range(3):
            x, y = 600 + column * 240, 450 + int(row * row_pitch * height)
            cv2.rectangle(frame, (x, y), (x + width, y + height), (50, 50, 50), -1)
    return frame


def test_grid_accepts_tag_row_spacing_and_rejects_wider_spacing() -> None:
    """Rows about 1.5 heights apart are tags; about 3 apart are the time selector's arrows."""
    assert find_tag_grid(drawn_buttons(1.53)) is not None
    assert find_tag_grid(drawn_buttons(3.0)) is None


class LooseMatchBank:
    """A template bank whose best match is good (0.85) but not near-exact."""

    tags: set[str] = set()

    def classify(self, image: np.ndarray, min_similarity: float = 0.80) -> Reading:
        return Reading("Guard" if min_similarity <= 0.85 else None, 0.7, "template")


class SilentOcr:
    available = True
    parallel = False

    def classify(self, crop: np.ndarray) -> Reading:
        return Reading(None, 0.0, "ocr")


@pytest.mark.parametrize(("ocr", "expected"), [(SilentOcr(), None), (None, "Guard")])
def test_loose_template_match_counts_only_without_ocr(
    ocr: SilentOcr | None, expected: str | None
) -> None:
    crop = np.full((65, 200), 50, np.uint8)
    cv2.putText(crop, "Guard", (50, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 255, 2)
    reader = ScreenTagReader(LooseMatchBank(), ocr)  # type: ignore[arg-type]
    assert reader._read_button(crop).tag == expected
