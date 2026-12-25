"""Locate the recruitment tag buttons without any pre-configured screen coordinates.

The tags sit in a 3 x 2 lattice of dark rounded rectangles on a light panel. Rather than
cropping fixed regions, this finds dark button-shaped blobs, then looks for the lattice by its
*ratios* (button width : column pitch : row pitch), which stay the same for every window size
and resolution because the game scales its interface with the window height.

The time-selector chevron buttons are nearly the same size as tag buttons; they are rejected
because their rows are about three button-heights apart instead of about one and a half.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from statistics import median
from typing import Any

import cv2
import numpy as np

log = logging.getLogger(__name__)

WORK_HEIGHT = 540  # detection runs on a copy scaled to this height, boxes are scaled back

# Dark button fill in grayscale, and what counts as a button-shaped blob (fractions of height).
DARK_MIN, DARK_MAX = 20, 90
MIN_WIDTH, MAX_WIDTH = 0.14, 0.23
MIN_HEIGHT, MAX_HEIGHT = 0.040, 0.075
MIN_ASPECT, MAX_ASPECT = 2.3, 4.0
MIN_FILL = 0.75

# Lattice ratios measured from real client screenshots (1080p and 1440p agree).
COLUMN_PITCH_RATIO = (1.08, 1.30)  # column pitch / button width
ROW_PITCH_RATIO = (1.35, 1.68)  # row pitch / button height (measured 1.53)
IDEAL_ROW_RATIO = 1.53
COLUMNS, ROWS = 3, 2
MIN_ANCHORS = 4  # dark buttons needed to trust a lattice

Box = tuple[int, int, int, int]  # x, y, width, height


@dataclass(frozen=True, slots=True)
class GridCell:
    index: int  # row-major: 0..2 top row, 3..5 bottom row
    box: Box  # full-frame pixels
    state: str  # "button" (holds a tag), "empty" (unused slot) or "unknown"


@dataclass(frozen=True, slots=True)
class TagGrid:
    cells: tuple[GridCell, ...]
    anchors: int  # how many dark buttons supported the lattice

    @property
    def buttons(self) -> tuple[GridCell, ...]:
        return tuple(c for c in self.cells if c.state == "button")


def _dark_boxes(small: Any) -> list[Box]:
    height = small.shape[0]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    mask = cv2.inRange(gray, DARK_MIN, DARK_MAX)
    # Close the holes the white label text leaves in each button.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8), iterations=2)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    boxes: list[Box] = []
    for i in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (MIN_WIDTH * height <= w <= MAX_WIDTH * height):
            continue
        if not (MIN_HEIGHT * height <= h <= MAX_HEIGHT * height):
            continue
        if not (MIN_ASPECT <= w / h <= MAX_ASPECT) or area / (w * h) < MIN_FILL:
            continue
        boxes.append((x, y, w, h))
    return boxes


def _cluster(values: list[float], tolerance: float) -> list[list[int]]:
    """Group indices of `values` that lie within `tolerance` of their neighbour."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups: list[list[int]] = []
    for i in order:
        if groups and values[i] - values[groups[-1][-1]] <= tolerance:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


def _fit_lattice(boxes: list[Box]) -> tuple[list[float], list[float], float, float, int] | None:
    """Return (column x-centres, row y-centres, width, height, anchors) for the tag lattice."""
    if len(boxes) < MIN_ANCHORS:
        return None
    w = median(b[2] for b in boxes)
    h = median(b[3] for b in boxes)
    cx = [b[0] + b[2] / 2 for b in boxes]
    cy = [b[1] + b[3] / 2 for b in boxes]

    rows = _cluster(cy, 0.4 * h)
    best: tuple[tuple[int, float], tuple[list[float], list[float], float, float, int]] | None = None
    for first, second in zip(rows, rows[1:], strict=False):
        pitch_y = median(cy[i] for i in second) - median(cy[i] for i in first)
        ratio_y = pitch_y / h
        if not (ROW_PITCH_RATIO[0] <= ratio_y <= ROW_PITCH_RATIO[1]):
            continue
        members = first + second
        cols = _cluster([cx[i] for i in members], 0.4 * w)
        # `cols` holds positions within `members`; map them back to box indices.
        centres = [median(cx[members[j]] for j in col) for col in cols]
        if len(centres) < 2 or len(members) < MIN_ANCHORS:
            continue
        pitch_x = median(b - a for a, b in zip(centres, centres[1:], strict=False))
        if not (COLUMN_PITCH_RATIO[0] <= pitch_x / w <= COLUMN_PITCH_RATIO[1]):
            continue
        row_y = [median(cy[i] for i in first), median(cy[i] for i in second)]
        # Place three columns; if only two were found, the third is the next one along.
        col_x = [centres[0] + k * pitch_x for k in range(COLUMNS)]
        if len(centres) == COLUMNS and abs(centres[-1] - col_x[-1]) > 0.4 * w:
            continue
        # Prefer the lattice with most supporting buttons, then the closest ratio to the real UI.
        score = (len(members), -abs(ratio_y - IDEAL_ROW_RATIO))
        candidate = (col_x, row_y, float(w), float(h), len(members))
        if best is None or score > best[0]:
            best = (score, candidate)
    return best[1] if best else None


def _cell_state(frame: Any, box: Box, dark_hit: bool) -> str:
    if dark_hit:
        return "button"
    x, y, w, h = box
    patch = frame[max(y, 0) : y + h, max(x, 0) : x + w]
    if patch.size == 0:
        return "unknown"
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    b, g, r = (float(patch[..., i].mean()) for i in range(3))
    if gray.std() < 14 and 120 < gray.mean() < 215 and abs(b - r) < 25:
        return "empty"  # flat mid-grey: the unused sixth slot
    if b - r > 60 and gray.std() > 25:
        return "button"  # a tag that has been selected turns blue and keeps its label
    return "unknown"


def find_tag_grid(frame: Any) -> TagGrid | None:
    """Find the 3 x 2 tag lattice in a BGR frame, or None if this is not the recruit screen."""
    height, width = frame.shape[:2]
    if height < 240:
        return None
    scale = WORK_HEIGHT / height
    small = cv2.resize(
        frame, (max(int(width * scale), 1), WORK_HEIGHT), interpolation=cv2.INTER_AREA
    )
    fitted = _fit_lattice(_dark_boxes(small))
    if fitted is None:
        return None
    col_x, row_y, w, h, anchors = fitted
    dark = _dark_boxes(small)

    cells: list[GridCell] = []
    for r, ry in enumerate(row_y):
        for c, cxm in enumerate(col_x):
            hit = any(abs(b[0] + b[2] / 2 - cxm) < 0.4 * w and abs(b[1] + b[3] / 2 - ry) < 0.4 * h
                      for b in dark)  # fmt: skip
            full = (
                int(round((cxm - w / 2) / scale)),
                int(round((ry - h / 2) / scale)),
                int(round(w / scale)),
                int(round(h / scale)),
            )
            cells.append(GridCell(r * COLUMNS + c, full, _cell_state(frame, full, hit)))
    grid = TagGrid(tuple(cells), anchors)
    log.debug("Tag grid: %d anchors, states %s", anchors, [c.state for c in cells])
    return grid
