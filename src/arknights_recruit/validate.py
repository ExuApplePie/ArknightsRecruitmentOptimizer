"""Distrust upstream data: strict allowlist checks on everything that ends up in the pool.

The pool is built from a community repository that anyone with push rights, or a compromised
account, could alter. Nothing in it is ever executed, but its text is printed in the overlay and
console and written into a pull request body, so text must be inert, and the numbers must be
plausible. These checks run when the pool is built *and* every time it is loaded, so a hand-edited
or maliciously modified pool file is caught as well.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from .models import RecruitPool
from .pool import PoolError

# Names may contain anything a real name could (any script, accents, apostrophes, quotes,
# periods, digits) so a game update never needs a code change. What is refused is what could
# act on a reader: control, format (bidi, zero-width), surrogate, private-use and unassigned
# characters, line breaks, and the characters that mean something to Markdown, HTML, shells and
# template engines.
FORBIDDEN_CHARS = frozenset("<>[]{}`\\$|;&*#%^=~@")
MAX_NAME_LEN = 60
_BAD_CATEGORIES = ("C", "Z")  # Cc Cf Cs Co Cn, and every separator except the plain space


def is_safe_text(value: object) -> bool:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_NAME_LEN or value != value.strip():
        return False
    for ch in value:
        if ch in FORBIDDEN_CHARS:
            return False
        if ch != " " and unicodedata.category(ch)[0] in _BAD_CATEGORIES:
            return False
    return "  " not in value


SAFE_ID = re.compile(r"^char_[a-z0-9_]{1,40}$")

# Plausible ranges. A refresh outside these is not a game update, it is a broken or hostile feed.
OPERATORS = (60, 1000)
TAGS = (10, 120)
MAX_OPERATORS_PER_ALLOWED_CHANGE = 25  # a bigger refresh is flagged in the PR text, not blocked


class UntrustedDataError(PoolError):
    """Upstream data failed a safety check."""


def check_text(kind: str, values: Iterable[str]) -> None:
    for value in values:
        if not is_safe_text(value):
            raise UntrustedDataError(f"Unsafe or malformed {kind}: {value!r}")


def validate_pool(pool: RecruitPool, *, check_size: bool = True) -> None:
    check_text("tag", pool.tags)
    check_text("unused tag", pool.unused_tags)
    check_text("special tag", pool.special_tags)
    tags = set(pool.tags)
    if check_size and not TAGS[0] <= len(tags) <= TAGS[1]:
        raise UntrustedDataError(f"Implausible number of tags: {len(tags)}")
    if check_size and not OPERATORS[0] <= len(pool.operators) <= OPERATORS[1]:
        raise UntrustedDataError(f"Implausible number of operators: {len(pool.operators)}")
    seen: set[str] = set()
    for op in pool.operators:
        check_text("operator name", [op.name])
        check_text("operator tag", op.tags)
        if not SAFE_ID.match(op.id) or op.id in seen:
            raise UntrustedDataError(f"Bad or duplicate operator id: {op.id!r}")
        seen.add(op.id)
        if not 1 <= op.rarity <= 6:
            raise UntrustedDataError(f"{op.name}: rarity {op.rarity} out of range")
        if not op.tags <= tags:
            raise UntrustedDataError(f"{op.name}: tags outside the pool's tag list")
    if not 60 <= pool.max_minutes <= 1440:
        raise UntrustedDataError(f"Implausible maximum recruit time: {pool.max_minutes}")
    for minutes, (low, high) in pool.rarity_by_time.items():
        if not (10 <= minutes <= pool.max_minutes and 1 <= low <= high <= 6):
            raise UntrustedDataError(f"Implausible rarity window at {minutes} min: {low}-{high}")
    if not all(1 <= v <= 6 for v in pool.special_tags.values()):
        raise UntrustedDataError("Special tag rarity out of range")


def check_change(old: RecruitPool, new: RecruitPool) -> list[str]:
    """Notes for the reviewer when a refresh is unusually large. Informational only."""
    old_names = {o.name for o in old.operators}
    new_names = {o.name for o in new.operators}
    churn = len(old_names ^ new_names)
    reasons: list[str] = []
    if churn > MAX_OPERATORS_PER_ALLOWED_CHANGE:
        reasons.append(f"{churn} operators added or removed at once")
    if len(set(new.tags) ^ set(old.tags)) > 4:
        reasons.append("more than 4 tags added or removed at once")
    return reasons
