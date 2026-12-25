"""Plain data types shared by the data layer, solver, vision and overlay."""

from __future__ import annotations

from dataclasses import dataclass, field

EXPECTED_TAGS = 5  # tag buttons on a recruitment screen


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
    reason: str  # "guaranteed-<n>-star", "robot-1-star" or "one-star-only" (no Robot tag)
    sort_key: tuple[int, int, int] = field(default=(0, 0, 0))


@dataclass(frozen=True, slots=True)
class TagDetection:
    """One recruitment tag button found on screen."""

    tag: str
    confidence: float  # 0..1, how sure the classifier is
    box: tuple[int, int, int, int]  # x, y, width, height in frame pixels


@dataclass(frozen=True, slots=True)
class ScanResult:
    """What a single look at the game window produced."""

    detections: tuple[TagDetection, ...]
    screen_found: bool  # False when the frame does not look like the recruitment screen

    @property
    def tags(self) -> tuple[str, ...]:
        return tuple(d.tag for d in self.detections)

    @property
    def min_confidence(self) -> float:
        return min((d.confidence for d in self.detections), default=0.0)

    def is_reliable(self, min_confidence: float) -> bool:
        """All the tags were found and each was read well enough to solve from."""
        return len(self.detections) == EXPECTED_TAGS and self.min_confidence >= min_confidence


@dataclass(frozen=True, slots=True)
class OverlayRow:
    """One line of the overlay: a combination and who it can give."""

    heading: str  # e.g. "Top Operator + Defender"
    detail: str  # e.g. "Hoshiguma, Saria"
    kind: str  # "star-6" .. "star-4", "robot", "info", "warning"
