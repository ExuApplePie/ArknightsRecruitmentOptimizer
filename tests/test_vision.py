"""Tag detection against real screenshots (borderless fullscreen, 1080p and 1440p)."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from arknights_recruit.vision.classify import TemplateBank, canonical, normalize_button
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
