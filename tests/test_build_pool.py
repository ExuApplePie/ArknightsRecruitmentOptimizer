from __future__ import annotations

from typing import Any

import pytest

from arknights_recruit.build_pool import (
    PoolBuildError,
    build_pool,
    parse_recruit_detail,
)
from arknights_recruit.pool import PoolError, load_pool, pool_from_dict, pool_to_dict

from .conftest import RECRUIT_DETAIL, make_characters, make_gacha


def test_parse_recruit_detail_groups_names_by_star() -> None:
    parsed = parse_recruit_detail(RECRUIT_DETAIL)
    assert parsed[1] == ["Lancet-2", "Justice Knight"]
    assert parsed[3] == ["Popukar", "Beanstalk"]
    assert parsed[6] == ["Hoshiguma", "Saria"]


def test_parse_recruit_detail_rejects_unrecognised_text() -> None:
    with pytest.raises(PoolBuildError):
        parse_recruit_detail("the game changed this text completely")


def test_build_resolves_quoted_names_and_derives_tags(pool: Any) -> None:
    by_name = {op.name: op for op in pool.operators}
    assert "'Justice Knight'" in by_name  # matched despite the literal quotes
    assert "Ghost" not in by_name  # unobtainable operators are ignored
    hoshiguma = by_name["Hoshiguma"]
    # profession + position + listed tags + derived rarity tag
    assert hoshiguma.tags == {"Defender", "Melee", "Defense", "DPS", "Top Operator"}
    assert "Senior Operator" in by_name["Ifrit"].tags


def test_same_name_different_rarity_is_disambiguated_by_star(pool: Any) -> None:
    ratings = {op.rarity for op in pool.operators if op.name.startswith("Hoshiguma")}
    assert ratings == {5, 6}


def test_tag_universe_is_data_driven(pool: Any) -> None:
    assert "Male" in pool.unused_tags  # defined by the game, carried by nobody
    assert "Male" not in pool.tags
    assert "Robot" in pool.tags


def test_rarity_windows_and_special_tags_are_converted_to_stars(pool: Any) -> None:
    assert pool.rarity_by_time[190] == (1, 4)
    assert pool.rarity_by_time[540] == (3, 5)
    assert pool.special_tags == {"Top Operator": 6, "Senior Operator": 5}


def test_unresolvable_operator_fails_loudly(
    gacha: dict[str, Any], characters: dict[str, Any]
) -> None:
    gacha["recruitDetail"] = RECRUIT_DETAIL.replace("Yato", "Missing Person")
    with pytest.raises(PoolBuildError, match="Missing Person"):
        build_pool(gacha, characters, check_size=False)


def test_unknown_profession_fails_loudly(gacha: dict[str, Any], characters: dict[str, Any]) -> None:
    characters["char_502_nblade"]["profession"] = "BARD"
    with pytest.raises(PoolBuildError, match="BARD"):
        build_pool(gacha, characters, check_size=False)


def test_tag_not_defined_by_game_fails_loudly(
    gacha: dict[str, Any], characters: dict[str, Any]
) -> None:
    characters["char_i1"]["tagList"] = ["Brand New Tag"]
    with pytest.raises(PoolBuildError, match="Brand New Tag"):
        build_pool(gacha, characters, check_size=False)


def test_fingerprint_is_stable_and_ignores_source_metadata() -> None:
    first = build_pool(make_gacha(), make_characters(), ref="master", check_size=False)
    second = build_pool(make_gacha(), make_characters(), ref="abc1234", check_size=False)
    assert first.fingerprint == second.fingerprint
    assert first.source != second.source


def test_fingerprint_changes_when_a_tag_changes() -> None:
    changed = make_characters()
    changed["char_i1"]["tagList"] = ["DPS", "Healing"]
    assert (
        build_pool(make_gacha(), make_characters(), check_size=False).fingerprint
        != build_pool(make_gacha(), changed, check_size=False).fingerprint
    )


def test_fingerprint_changes_when_rarity_windows_change() -> None:
    changed = make_gacha()
    changed["recruitRarityTable"]["540"] = {"rarityStart": 1, "rarityEnd": 4}
    assert (
        build_pool(make_gacha(), make_characters(), check_size=False).fingerprint
        != build_pool(changed, make_characters(), check_size=False).fingerprint
    )


def test_pool_round_trips_through_json(pool: Any) -> None:
    assert pool_from_dict(pool_to_dict(pool)) == pool


def test_pool_rejects_unknown_schema(pool: Any) -> None:
    data = pool_to_dict(pool)
    data["schema_version"] = 999
    with pytest.raises(PoolError):
        pool_from_dict(data)


def test_bundled_pool_loads_and_satisfies_game_rules() -> None:
    """Structural rules that must hold for any future data refresh."""
    pool = load_pool()
    assert pool.operators and pool.fingerprint.startswith("sha256:")
    top = [op for op in pool.operators if "Top Operator" in op.tags]
    senior = [op for op in pool.operators if "Senior Operator" in op.tags]
    assert top and all(op.rarity == 6 for op in top)
    assert senior and all(op.rarity == 5 for op in senior)
    assert all(op.tags <= set(pool.tags) for op in pool.operators)
    assert set(pool.tags).isdisjoint(pool.unused_tags)


def test_missing_game_fields_and_odd_values_fail_loudly() -> None:
    no_tags = make_gacha()
    del no_tags["gachaTags"]
    odd_special = make_gacha()
    odd_special["specialTagRarityTable"] = {"11": [4, 5]}
    odd_rarity = make_characters()
    odd_rarity["char_i1"]["rarity"] = "SIX"
    for gacha, characters in (
        (no_tags, make_characters()),
        (odd_special, make_characters()),
        (make_gacha(), odd_rarity),
        (make_gacha("All Possible Operators but no list"), make_characters()),
    ):
        with pytest.raises(PoolBuildError):
            build_pool(gacha, characters, check_size=False)
