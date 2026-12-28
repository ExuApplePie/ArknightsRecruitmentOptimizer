from __future__ import annotations

import pytest

from arknights_recruit import solver
from arknights_recruit.models import RecruitPool
from arknights_recruit.pool import load_pool


def names(result: object) -> set[str]:
    return {op.name for op in result.operators}  # type: ignore[attr-defined]


def test_combination_requires_all_tags(pool: RecruitPool) -> None:
    result = solver.evaluate(pool, ["Defender", "Melee"], 540)
    # The 6-star Hoshiguma is excluded (no Top Operator tag); the 5-star one matches.
    assert names(result) == {"Hoshiguma5"}


def test_top_operator_guarantees_six_star_at_max_time(pool: RecruitPool) -> None:
    result = solver.evaluate(pool, ["Top Operator"], 540)
    assert names(result) == {"Hoshiguma", "Saria"}
    assert result.min_rarity == 6


def test_top_operator_does_nothing_below_max_time(pool: RecruitPool) -> None:
    assert solver.evaluate(pool, ["Top Operator"], 460).operators == ()


def test_senior_operator_guarantees_five_star(pool: RecruitPool) -> None:
    result = solver.evaluate(pool, ["Senior Operator"], 540)
    assert result.min_rarity == 5 and result.max_rarity == 5


def test_six_stars_never_appear_without_top_operator(pool: RecruitPool) -> None:
    result = solver.evaluate(pool, ["Defender"], 540)
    assert all(op.rarity < 6 for op in result.operators)
    assert "Saria" not in names(result)


def test_duration_limits_rarity_window(pool: RecruitPool) -> None:
    assert solver.rarity_window(pool, 190) == (1, 4)
    assert solver.rarity_window(pool, 195) == (1, 4)  # rounds down to the 190 row
    short = solver.evaluate(pool, ["Robot"], 190)
    long = solver.evaluate(pool, ["Robot"], 540)
    assert names(short) == {"Lancet-2", "'Justice Knight'"}
    assert long.operators == ()  # 1★ operators cannot appear at 9 hours


def test_rarity_window_rejects_out_of_range_time(pool: RecruitPool) -> None:
    with pytest.raises(ValueError):
        solver.rarity_window(pool, 5)
    with pytest.raises(ValueError):
        solver.rarity_window(pool, 600)


def test_narrowing_tags_are_kept(pool: RecruitPool) -> None:
    combos = {c.tags for c in solver.all_combos(pool, ["Top Operator", "Defender"], 540)}
    assert ("Top Operator",) in combos
    # Adding Defender leaves {Hoshiguma, Saria} unchanged (both are Defenders in the synthetic
    # data), so that pair is dropped as redundant. Healing does narrow the result.
    assert ("Defender", "Top Operator") not in combos
    combos = {c.tags for c in solver.all_combos(pool, ["Top Operator", "Healing"], 540)}
    assert ("Healing", "Top Operator") in combos


def test_identical_superset_is_dropped(pool: RecruitPool) -> None:
    # Both 1-star robots are Ranged, so Robot+Ranged adds nothing over Robot at 3 hours.
    combos = {c.tags for c in solver.all_combos(pool, ["Robot", "Ranged"], 190)}
    assert ("Robot",) in combos
    assert ("Ranged", "Robot") not in combos


def test_highlights_show_guaranteed_four_star_and_robot_one_star(pool: RecruitPool) -> None:
    found = solver.highlights(pool, ["Top Operator", "Robot", "Healing"])
    reasons = {(h.reason, h.result.tags) for h in found}
    assert ("guaranteed-6-star", ("Top Operator",)) in reasons
    assert ("robot-1-star", ("Robot",)) in reasons
    robot = next(h for h in found if h.reason == "robot-1-star" and h.result.tags == ("Robot",))
    assert robot.result.minutes == solver.longest_minutes_with_rarity(pool, 1)
    # Best rarity first, robots last.
    assert found[0].reason.startswith("guaranteed-6")
    assert found[-1].reason == "robot-1-star"


def test_highlights_can_hide_robots(pool: RecruitPool) -> None:
    found = solver.highlights(pool, ["Robot", "Healing"], include_robot_one_star=False)
    assert all(h.reason != "robot-1-star" for h in found)


def test_unknown_tags_do_not_crash(pool: RecruitPool) -> None:
    assert solver.evaluate(pool, ["Not A Tag"], 540).operators == ()


def test_real_pool_known_combinations() -> None:
    """Long-standing community knowledge; if this fails after a data refresh, look closely."""
    pool = load_pool()
    result = solver.evaluate(pool, ["Top Operator", "Defender"], 540)
    assert {"Hoshiguma", "Saria"} <= names(result)
    assert result.min_rarity == 6
    assert solver.evaluate(pool, ["Senior Operator"], 540).min_rarity == 5


def test_one_star_only_combination_is_shown_without_the_robot_tag(pool: RecruitPool) -> None:
    """Elemental is carried only by a 1★ robot, so it is a 1★-only combination on its own."""
    found = solver.highlights(pool, ["Elemental", "Healing", "Defender"])
    elemental = next(h for h in found if h.result.tags == ("Elemental",))
    assert elemental.reason == "one-star-only"
    assert names(elemental.result) == {"'Justice Knight'"}
    assert elemental.result.minutes == solver.longest_minutes_with_rarity(pool, 1)


def test_one_star_only_respects_the_setting_and_mixed_results(pool: RecruitPool) -> None:
    hidden = solver.highlights(pool, ["Elemental"], include_robot_one_star=False)
    assert all(h.reason != "one-star-only" for h in hidden)
    # Melee can give 2★ to 4★ operators too at this duration, so it is not a 1★-only combination.
    assert all(h.reason != "one-star-only" for h in solver.highlights(pool, ["Melee"]))


def test_robot_and_elemental_together_are_listed_once_each(pool: RecruitPool) -> None:
    found = solver.highlights(pool, ["Elemental", "Robot"])
    combos = [h.result.tags for h in found if h.reason in {"robot-1-star", "one-star-only"}]
    assert ("Elemental",) in combos and ("Robot",) in combos
    assert ("Elemental", "Robot") not in combos  # same operators as Elemental alone


def test_real_pool_elemental_only_gives_a_one_star_robot() -> None:
    """The game data says only PhonoR-0 (a 1★ robot) carries Elemental; recheck after a refresh."""
    pool = load_pool()
    elemental = [op for op in pool.operators if "Elemental" in op.tags]
    assert [(op.name, op.rarity) for op in elemental] == [("PhonoR-0", 1)]
    found = solver.highlights(pool, ["Elemental", "Healing", "Defender", "Starter", "AoE"])
    assert any(h.reason == "one-star-only" and h.result.tags == ("Elemental",) for h in found)
    # Every 1★ operator is a robot, which is why "1★ only" and "Robot" nearly coincide.
    assert all("Robot" in op.tags for op in pool.operators if op.rarity == 1)


def test_real_pool_non_robot_one_star_only_combinations_are_the_known_few() -> None:
    """Besides Elemental, only a handful of two-tag combinations give nothing but one 1★ robot."""
    from itertools import combinations

    pool = load_pool()
    minutes = solver.longest_minutes_with_rarity(pool, 1)
    only = {
        sub
        for k in (1, 2)
        for sub in combinations(sorted(pool.tags), k)
        if "Robot" not in sub
        and (r := solver.evaluate(pool, sub, minutes)).operators
        and all(op.rarity == 1 for op in r.operators)
    }
    minimal = {s for s in only if not any(set(t) < set(s) for t in only)}
    assert minimal == {
        ("Elemental",),
        ("Crowd-Control", "Melee"),
        ("Crowd-Control", "Vanguard"),
        ("Nuker", "Specialist"),
        ("Sniper", "Support"),
    }


def test_a_guaranteed_four_star_is_highlighted_and_lower_is_not(pool: RecruitPool) -> None:
    """The threshold itself: exactly 4★ counts, and a combination that can give 3★ does not."""
    found = solver.highlights(pool, ["Specialist", "DPS"], include_robot_one_star=False)
    reasons = {h.result.tags: h.reason for h in found}
    assert reasons[("Specialist",)] == "guaranteed-4-star"
    assert ("DPS",) not in reasons  # Popukar (3★) can come from DPS alone
