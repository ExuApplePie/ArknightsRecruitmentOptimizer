from __future__ import annotations

import pytest

from arknights_recruit.geometry import Rect, place_overlay
from arknights_recruit.hotkeys import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    parse_hotkey,
)


def test_parse_modifier_combination() -> None:
    hk = parse_hotkey("Ctrl+Alt+R")
    assert hk.modifiers == MOD_CONTROL | MOD_ALT
    assert hk.vk == ord("R")
    assert not hk.is_single_key


@pytest.mark.parametrize(
    ("text", "modifiers", "vk"),
    [
        ("ctrl+shift+f5", MOD_CONTROL | MOD_SHIFT, 0x74),
        ("win+1", MOD_WIN, ord("1")),
        ("alt+space", MOD_ALT, 0x20),
        ("ctrl+`", MOD_CONTROL, 0xC0),
        ("ctrl+alt+period", MOD_CONTROL | MOD_ALT, 0xBE),
        ("F12", 0, 0x7B),
    ],
)
def test_parse_various_keys(text: str, modifiers: int, vk: int) -> None:
    hk = parse_hotkey(text)
    assert (hk.modifiers, hk.vk) == (modifiers, vk)


def test_single_key_is_flagged() -> None:
    assert parse_hotkey("f9").is_single_key


@pytest.mark.parametrize(
    "text",
    ["", "ctrl+", "ctrl+alt", "ctrl+a+b", "ctrl+ctrl+a", "ctrl+banana", "f99", "ctrl++"],
)
def test_bad_hotkeys_are_rejected(text: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(text)


GAME = Rect(100, 50, 1700, 950)


@pytest.mark.parametrize(
    ("corner", "expected"),
    [
        ("top-left", (116, 66)),
        ("top-right", (1700 - 400 - 16, 66)),
        ("bottom-left", (116, 950 - 300 - 16)),
        ("bottom-right", (1700 - 400 - 16, 950 - 300 - 16)),
    ],
)
def test_overlay_corners(corner: str, expected: tuple[int, int]) -> None:
    assert place_overlay(corner, GAME, (400, 300)) == expected


def test_overlay_larger_than_area_is_clamped_to_its_origin() -> None:
    assert place_overlay("bottom-right", Rect(0, 0, 200, 100), (500, 500)) == (0, 0)


def test_overlay_rejects_unknown_corner() -> None:
    with pytest.raises(ValueError):
        place_overlay("middle", GAME, (10, 10))


def test_rect_properties() -> None:
    assert (GAME.width, GAME.height, GAME.area) == (1600, 900, 1_440_000)
