"""Plain data types shared by the data layer, solver, vision and overlay."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Operator:
    """A recruitable operator and every recruitment tag that selects it."""

    id: str
    name: str
    rarity: int  # 1..6 stars
    tags: frozenset[str]


@dataclass(frozen=True, slots=True)
class RecruitPool:
    """Everything the solver needs, distilled from the game's own data tables."""

    schema_version: int
    fingerprint: str
    source: dict[str, str]
    # Tags that at least one recruitable operator carries (what can appear on screen).
    tags: tuple[str, ...]
    # Tags the game defines but no recruitable operator carries (informational).
    unused_tags: tuple[str, ...]
    # Recruitment duration in minutes -> (lowest star, highest star) that can appear.
    rarity_by_time: dict[int, tuple[int, int]]
    # Tags that unlock a rarity regardless of duration, e.g. "Top Operator" -> 6 stars.
    special_tags: dict[str, int]
    operators: tuple[Operator, ...]
    max_minutes: int = 540

    def operator_names(self) -> list[str]:
        return [op.name for op in self.operators]


@dataclass(frozen=True, slots=True)
class ComboResult:
    """One tag combination and the operators it can produce at a given duration."""

    tags: tuple[str, ...]
    minutes: int
    operators: tuple[Operator, ...]

    @property
    def min_rarity(self) -> int:
        """Guaranteed minimum star rating (0 if the combination yields nobody)."""
        return min((op.rarity for op in self.operators), default=0)

    @property
    def max_rarity(self) -> int:
        return max((op.rarity for op in self.operators), default=0)


@dataclass(frozen=True, slots=True)
class Highlight:
    """A combination worth showing on the overlay, and why."""

    result: ComboResult
    reason: str  # "guaranteed-<n>-star" or "robot-1-star"
    sort_key: tuple[int, int, int] = field(default=(0, 0, 0))
