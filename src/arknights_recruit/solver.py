"""Which operators can a set of recruitment tags produce, and which combinations are worth it?

Rules implemented (all taken from the game's own tables, see ADR 0003):

* A tag combination yields every recruitable operator that carries *all* of its tags.
* The recruitment duration limits the star ratings that can appear (``rarity_by_time``).
* "Top Operator" / "Senior Operator" unlock 6★ / 5★ operators, but only at the maximum
  duration (the game text: "...and the recruitment time is set to 9 hours...").
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from itertools import combinations

from .models import ComboResult, Highlight, Operator, RecruitPool

log = logging.getLogger(__name__)

MAX_TAGS_PER_COMBO = 3  # the game lets you pick at most three tags


def rarity_window(pool: RecruitPool, minutes: int) -> tuple[int, int]:
    """Lowest and highest star rating that can appear at `minutes` (rounded down to 10)."""
    if minutes < 10 or minutes > pool.max_minutes:
        raise ValueError(f"minutes must be between 10 and {pool.max_minutes}, got {minutes}")
    key = max(m for m in pool.rarity_by_time if m <= minutes)
    return pool.rarity_by_time[key]


def _allowed_ratings(pool: RecruitPool, tags: Iterable[str], minutes: int) -> set[int]:
    low, high = rarity_window(pool, minutes)
    allowed = set(range(low, high + 1))
    if minutes >= pool.max_minutes:
        allowed.update(stars for tag, stars in pool.special_tags.items() if tag in set(tags))
    return allowed


def evaluate(pool: RecruitPool, tags: Sequence[str], minutes: int | None = None) -> ComboResult:
    """Operators that `tags` can produce at `minutes` (default: the maximum duration)."""
    minutes = pool.max_minutes if minutes is None else minutes
    wanted = frozenset(tags)
    unknown = wanted - set(pool.tags)
    if unknown:
        log.warning("Tags not in the recruitment pool: %s", sorted(unknown))
    allowed = _allowed_ratings(pool, wanted, minutes)
    matches = tuple(op for op in pool.operators if wanted <= op.tags and op.rarity in allowed)
    return ComboResult(tuple(sorted(wanted)), minutes, matches)


def all_combos(
    pool: RecruitPool,
    available: Sequence[str],
    minutes: int | None = None,
    *,
    max_size: int = MAX_TAGS_PER_COMBO,
) -> list[ComboResult]:
    """Every useful combination of `available` tags (1..max_size tags) with results.

    A combination is dropped when a smaller subset already yields exactly the same
    operators, because the extra tag would only use up a slot for nothing.
    """
    unique = sorted(set(available))
    found: dict[tuple[str, ...], ComboResult] = {}
    for size in range(1, min(max_size, len(unique)) + 1):
        for subset in combinations(unique, size):
            result = evaluate(pool, subset, minutes)
            if result.operators:
                found[subset] = result

    def redundant(subset: tuple[str, ...], result: ComboResult) -> bool:
        ops = set(result.operators)
        for size in range(1, len(subset)):
            for smaller in combinations(subset, size):
                other = found.get(smaller)
                if other is not None and set(other.operators) == ops:
                    return True
        return False

    return [r for subset, r in found.items() if not redundant(subset, r)]


def longest_minutes_with_rarity(pool: RecruitPool, stars: int) -> int | None:
    """The longest duration at which `stars`-star operators can still appear."""
    times = [m for m, (low, high) in pool.rarity_by_time.items() if low <= stars <= high]
    return max(times) if times else None


def highlights(
    pool: RecruitPool,
    available: Sequence[str],
    *,
    minutes: int | None = None,
    min_guaranteed_stars: int = 4,
    include_robot_one_star: bool = True,
    robot_tag: str = "Robot",
) -> list[Highlight]:
    """Combinations worth showing: a guaranteed `min_guaranteed_stars`+ result, or 1★ only.

    1★ operators can only be recruited at short durations, so a 1★ combination is shown at the
    longest duration that still allows them. Besides Robot combinations this includes any other
    combination whose every possible operator is 1★ (today that is Elemental, which only
    PhonoR-0 carries), even when the Robot tag itself is not on screen.
    """
    minutes = pool.max_minutes if minutes is None else minutes
    out: list[Highlight] = []
    seen: set[tuple[str, ...]] = set()

    for result in all_combos(pool, available, minutes):
        if result.min_rarity >= min_guaranteed_stars:
            out.append(
                Highlight(
                    result,
                    f"guaranteed-{result.min_rarity}-star",
                    (-result.min_rarity, -result.max_rarity, len(result.tags)),
                )
            )
            seen.add(result.tags)

    robot_minutes = longest_minutes_with_rarity(pool, 1)
    if include_robot_one_star and robot_minutes is not None and robot_tag in available:
        for result in all_combos(pool, available, robot_minutes):
            if robot_tag in result.tags and any(op.rarity == 1 for op in result.operators):
                one_star = tuple(op for op in result.operators if op.rarity == 1)
                if not one_star or result.tags in seen:
                    continue
                out.append(Highlight(result, "robot-1-star", (1, 0, len(result.tags))))

    if include_robot_one_star and robot_minutes is not None:
        shown = {h.result.tags for h in out}
        for result in all_combos(pool, available, robot_minutes):
            if (
                robot_tag not in result.tags
                and result.tags not in shown
                and result.operators
                and all(op.rarity == 1 for op in result.operators)
            ):
                out.append(Highlight(result, "one-star-only", (1, 0, len(result.tags))))

    out.sort(key=lambda h: (h.sort_key, h.result.tags))
    return out


def format_operators(operators: Iterable[Operator], limit: int | None = None) -> str:
    """'Hoshiguma, Saria' style listing, highest rarity first; `limit` adds '+N more'."""
    names = [op.name for op in sorted(operators, key=lambda o: (-o.rarity, o.name))]
    if limit is not None and len(names) > limit:
        return ", ".join(names[:limit]) + f" +{len(names) - limit} more"
    return ", ".join(names)


def format_operators_by_rarity(operators: Iterable[Operator], limit: int | None = None) -> str:
    """One line per rarity, highest first: '6★ Hoshiguma, Saria' newline '5★ Ptilopsis'.

    `limit` caps the total names shown (highest rarities are kept) and adds '+N more'.
    """
    ordered = sorted(operators, key=lambda o: (-o.rarity, o.name))
    shown = ordered if limit is None else ordered[:limit]
    lines: list[str] = []
    for rarity in sorted({op.rarity for op in shown}, reverse=True):
        names = ", ".join(op.name for op in shown if op.rarity == rarity)
        lines.append(f"{rarity}★ {names}")
    if limit is not None and len(ordered) > limit:
        lines[-1] += f" +{len(ordered) - limit} more"
    return "\n".join(lines)
