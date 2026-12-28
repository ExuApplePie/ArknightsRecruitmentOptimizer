"""The fixed vocabulary of tags the reader is allowed to return.

This is the hand-maintained list carried over from the original `const.ALL_TAGS` on `main`, plus
`Elemental` (added to the game later). The
reader only ever answers with one of these spellings (ASCII hyphens, matching the pool), so a
misread can never produce a tag the solver does not know. If the game adds a tag, add it here
and add a labelled screenshot to `tests/fixtures/manifest.json`.
"""

from __future__ import annotations

ALL_TAGS: tuple[str, ...] = (
    "Starter",
    "Senior Operator",
    "Top Operator",
    "Melee",
    "Ranged",
    "Guard",
    "Medic",
    "Vanguard",
    "Caster",
    "Sniper",
    "Defender",
    "Supporter",
    "Specialist",
    "Healing",
    "Support",
    "DPS",
    "AoE",
    "Slow",
    "Survival",
    "Defense",
    "Debuff",
    "Shift",
    "Crowd-Control",
    "Nuker",
    "Summon",
    "Elemental",
    "Fast-Redeploy",
    "Robot",
    "DP-Recovery",
)
