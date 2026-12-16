"""Small pure geometry helpers shared by capture and the overlay."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def area(self) -> int:
        return max(self.width, 0) * max(self.height, 0)


def place_overlay(
    corner: str, area: Rect, size: tuple[int, int], margin: int = 16
) -> tuple[int, int]:
    """Top-left position that puts a `size` window in `corner` of `area`, inside `margin`.

    The result is clamped so the window is never positioned outside `area` even when it is
    larger than the area.
    """
    width, height = size
    if corner not in {"top-left", "top-right", "bottom-left", "bottom-right"}:
        raise ValueError(f"unknown corner {corner!r}")
    x = area.left + margin if corner.endswith("left") else area.right - width - margin
    y = area.top + margin if corner.startswith("top") else area.bottom - height - margin
    x = min(max(x, area.left), max(area.right - width, area.left))
    y = min(max(y, area.top), max(area.bottom - height, area.top))
    return x, y
