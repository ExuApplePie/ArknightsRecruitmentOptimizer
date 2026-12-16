"""Distrust upstream data: strict allowlist checks on everything that ends up in the pool.

The pool is built from a community repository that anyone with push rights, or a compromised
account, could alter. Nothing in it is ever executed, but its text is printed in the overlay and
console and written into a pull request body, so text must be inert, and the numbers must be
plausible. These checks run when the pool is built *and* every time it is loaded, so a hand-edited
or maliciously modified pool file is caught as well.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .models import RecruitPool
from .pool import PoolError

# Letters (any script), digits, space and a few name punctuation marks. Deliberately excludes
# control characters, bidi overrides, zero-width characters, markup, quotes and backticks, so a
# value cannot hide text, break out of a code fence, or smuggle a command or link.
# One pair of surrounding quotes is allowed because upstream stores 'Justice Knight' that way.
SAFE_NAME = re.compile(r"^['\"]?[^\W_](?:[\w .'’:+\-–·]*[^\W_.])?['\"]?$")
SAFE_ID = re.compile(r"^char_[a-z0-9_]{1,40}$")
MAX_NAME_LEN = 40

# Plausible ranges. A refresh outside these is not a game update, it is a broken or hostile feed.
OPERATORS = (60, 400)
TAGS = (10, 60)
MAX_OPERATORS_PER_ALLOWED_CHANGE = 25  # added + removed in one refresh before a human must --force


class UntrustedDataError(PoolError):
    """Upstream data failed a safety check."""


def check_text(kind: str, values: Iterable[str]) -> None:
    for value in values:
        if not isinstance(value, str) or len(value) > MAX_NAME_LEN or not SAFE_NAME.match(value):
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
    """Reasons a refresh looks too big to accept without a person looking closely."""
    old_names = {o.name for o in old.operators}
    new_names = {o.name for o in new.operators}
    churn = len(old_names ^ new_names)
    reasons: list[str] = []
    if churn > MAX_OPERATORS_PER_ALLOWED_CHANGE:
        reasons.append(f"{churn} operators added or removed at once")
    if len(set(new.tags) ^ set(old.tags)) > 4:
        reasons.append("more than 4 tags added or removed at once")
    return reasons
