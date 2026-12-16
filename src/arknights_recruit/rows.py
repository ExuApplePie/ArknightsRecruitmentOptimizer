"""Turn solver highlights into the rows the overlay draws (pure, so easy to test)."""

from __future__ import annotations

from collections.abc import Sequence

from .models import Highlight, OverlayRow
from .solver import format_operators


def _clock(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d}:00"


MAX_NAMES = 8


def highlight_to_row(highlight: Highlight, max_names: int = MAX_NAMES) -> OverlayRow:
    result = highlight.result
    heading = " + ".join(result.tags)
    if highlight.reason == "robot-1-star":
        one_star = [op for op in result.operators if op.rarity == 1]
        return OverlayRow(
            f"{heading}  (set {_clock(result.minutes)} or less)",
            format_operators(one_star, max_names),
            "robot",
        )
    return OverlayRow(
        heading, format_operators(result.operators, max_names), f"star-{result.min_rarity}"
    )


def build_rows(
    highlights: Sequence[Highlight], max_rows: int, max_names: int = MAX_NAMES
) -> list[OverlayRow]:
    """The best `max_rows` rows, with a trailing note when some were cut."""
    rows = [highlight_to_row(h, max_names) for h in highlights[:max_rows]]
    hidden = len(highlights) - len(rows)
    if hidden > 0:
        rows.append(
            OverlayRow(f"+{hidden} more combinations", "see the log or `ark-recruit solve`", "info")
        )
    return rows


def nothing_to_show_row() -> OverlayRow:
    return OverlayRow("No 4★+ or robot combinations", "Recycle or recruit for tokens", "info")
