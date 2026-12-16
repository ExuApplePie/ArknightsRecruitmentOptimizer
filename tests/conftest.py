"""Shared fixtures: a tiny synthetic copy of the game's tables, so tests never need the network."""

from __future__ import annotations

from typing import Any

import pytest

from arknights_recruit.build_pool import build_pool
from arknights_recruit.models import RecruitPool

TAGS = [
    (1, "Guard"), (2, "Sniper"), (3, "Defender"), (4, "Medic"), (6, "Caster"), (7, "Specialist"), (8, "Vanguard"), (9, "Melee"), (10, "Ranged"),
    (11, "Top Operator"), (14, "Senior Operator"), (15, "Healing"), (17, "Starter"),
    (19, "DPS"), (22, "Defense"), (28, "Robot"), (1012, "Male"), (1020, "Elemental"),
]  # fmt: skip

RECRUIT_DETAIL = (
    "<@rc.title>Recruit Rules</>\n\nrules text\n\n<@rc.subtitle>All Possible Operators</>\n\n"
    "★\n<@rc.eml>Lancet-2</> / <@rc.eml>Justice Knight</>\n--------------------\n"
    "★★\n<@rc.eml>Yato</>\n--------------------\n"
    "★★★\nPopukar / Beanstalk\n--------------------\n"
    "★★★★\nGravel\n--------------------\n"
    "★★★★★\nIfrit / Hoshiguma5\n--------------------\n"
    "★★★★★★\nHoshiguma / Saria"
)


def _char(name: str, tier: int, profession: str, position: str, tags: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "rarity": f"TIER_{tier}",
        "profession": profession,
        "position": position,
        "tagList": tags,
        "isNotObtainable": False,
    }


def make_characters() -> dict[str, Any]:
    return {
        "char_285_medic2": _char("Lancet-2", 1, "MEDIC", "RANGED", ["Robot", "Healing"]),
        # The game stores this name with literal quotes; the recruit list does not.
        "char_4000_jnight": _char(
            "'Justice Knight'", 1, "SNIPER", "RANGED", ["Robot", "Elemental"]
        ),
        "char_502_nblade": _char("Yato", 2, "PIONEER", "MELEE", ["Starter"]),
        "char_i1": _char("Popukar", 3, "WARRIOR", "MELEE", ["DPS"]),
        "char_i2": _char("Beanstalk", 3, "PIONEER", "MELEE", []),
        "char_i3": _char("Gravel", 4, "SPECIAL", "MELEE", []),
        "char_i4": _char("Ifrit", 5, "CASTER", "RANGED", ["DPS"]),
        "char_i5": _char("Hoshiguma5", 5, "TANK", "MELEE", ["Defense", "DPS"]),
        "char_i6": _char("Hoshiguma", 6, "TANK", "MELEE", ["Defense", "DPS"]),
        "char_i7": _char("Saria", 6, "TANK", "RANGED", ["Healing", "Defense"]),
        # Must be ignored: unobtainable and non-operator entries.
        "char_x1": {**_char("Ghost", 4, "MEDIC", "RANGED", []), "isNotObtainable": True},
        "token_x2": _char("Token", 1, "TOKEN", "MELEE", []),
    }


def make_gacha(detail: str = RECRUIT_DETAIL) -> dict[str, Any]:
    ranges = {10: (0, 3), 190: (0, 3), 240: (1, 4), 460: (2, 4), 540: (2, 4)}
    return {
        "gachaTags": [{"tagId": i, "tagName": n, "tagGroup": i} for i, n in TAGS],
        "recruitRarityTable": {
            str(m): {"rarityStart": lo, "rarityEnd": hi} for m, (lo, hi) in ranges.items()
        },
        "specialTagRarityTable": {"11": [5], "14": [4]},
        "recruitPool": {"recruitConstants": {"maxRecruitTime": 540}},
        "recruitDetail": detail,
    }


@pytest.fixture
def characters() -> dict[str, Any]:
    return make_characters()


@pytest.fixture
def gacha() -> dict[str, Any]:
    return make_gacha()


@pytest.fixture
def pool(gacha: dict[str, Any], characters: dict[str, Any]) -> RecruitPool:
    return build_pool(gacha, characters, check_size=False)
