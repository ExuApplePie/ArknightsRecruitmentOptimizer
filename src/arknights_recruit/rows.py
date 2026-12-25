"""Turn solver highlights into the rows the overlay draws (pure, so easy to test)."""

from __future__ import annotations

from collections.abc import Sequence

from .models import Highlight, OverlayRow, TagDetection
from .solver import format_operators_by_rarity


def _clock(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}:00"


ONE_STAR_REASONS = frozenset({"robot-1-star", "one-star-only"})
MAX_NAMES: int | None = None  # None shows every operator, grouped by rarity


def highlight_to_row(highlight: Highlight, max_names: int | None = MAX_NAMES) -> OverlayRow:
    result = highlight.result
    heading = " + ".join(result.tags)
    if highlight.reason in ONE_STAR_REASONS:
        one_star = [op for op in result.operators if op.rarity == 1]
        return OverlayRow(
            f"{heading}  (1★ only, set {_clock(result.minutes)} or less)",
            format_operators_by_rarity(one_star, max_names),
            "robot",
        )
    return OverlayRow(
        heading,
        format_operators_by_rarity(result.operators, max_names),
        f"star-{result.min_rarity}",
    )


def build_rows(
    highlights: Sequence[Highlight], max_rows: int, max_names: int | None = MAX_NAMES
) -> list[OverlayRow]:
    """The best `max_rows` rows, with a trailing note when some were cut."""
    rows = [highlight_to_row(h, max_names) for h in highlights[:max_rows]]
    hidden = len(highlights) - len(rows)
    if hidden > 0:
        rows.append(
            OverlayRow(
                f"+{hidden} more combinations",
                "run `ark-recruit solve` with these tags to list them",
                "info",
            )
        )
    return rows


def nothing_to_show_row(one_star: bool = True) -> OverlayRow:
    heading = "No 4★+ or 1★-only combinations" if one_star else "No 4★+ combinations"
    return OverlayRow(heading, "Recycle or recruit for tokens", "info")


def seen_row(detections: Sequence[TagDetection], min_confidence: float) -> OverlayRow:
    """A small 'Saw: ...' line: every tag the reader found, with doubtful ones marked `?`."""
    names = [
        d.tag if d.tag != "?" and d.confidence >= min_confidence else f"{d.tag.rstrip('?')}?"
        for d in detections
    ]
    return OverlayRow("Saw: " + "  ·  ".join(names), "", "seen")
