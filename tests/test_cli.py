from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path

import pytest

from arknights_recruit import cli
from arknights_recruit.cli import EXIT_DRIFT, EXIT_ERROR, EXIT_OK, main, resolve_tags
from arknights_recruit.models import RecruitPool, ScanResult, TagDetection
from arknights_recruit.pool import load_pool

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))


def test_solve_prints_guaranteed_combinations(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "Top Operator", "Defender", "Medic"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Defender + Top Operator" in out and "Hoshiguma" in out


def test_solve_accepts_sloppy_tag_names(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "top operator", "defendr"]) == EXIT_OK
    assert "Defender + Top Operator" in capsys.readouterr().out


def test_solve_rejects_unknown_tag(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "definitely not a tag"]) == EXIT_ERROR
    assert "Unknown tag" in capsys.readouterr().err


def test_solve_rejects_more_than_five_tags(capsys: pytest.CaptureFixture[str]) -> None:
    six = ["Guard", "Medic", "Melee", "Ranged", "DPS", "Healing"]
    assert main(["solve", *six]) == EXIT_ERROR


def test_solve_all_lists_every_useful_combination(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "Healing", "Defender", "--all"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Defender + Healing" in out  # narrows Healing, so it is kept
    assert "Healing:" in out and "Defender:" in out


def test_solve_all_drops_tags_that_add_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    # Every Medic also carries Healing, so Healing + Medic would just repeat Medic.
    assert main(["solve", "Healing", "Medic", "--all"]) == EXIT_OK
    assert "Healing + Medic" not in capsys.readouterr().out


def test_config_init_is_idempotent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["config", "init"]) == EXIT_OK
    assert main(["config", "init"]) == EXIT_OK
    assert "already exists" in capsys.readouterr().out
    assert (tmp_path / "ark-recruit" / "config.toml").exists()


def test_bad_config_is_reported_not_raised(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[solver]\nminutes = 5\n", encoding="utf-8")
    assert main(["--config", str(bad), "solve", "Guard"]) == EXIT_ERROR
    assert "minutes" in capsys.readouterr().err


def test_resolve_tags_is_case_insensitive() -> None:
    pool = load_pool()
    assert resolve_tags(pool, ["ROBOT", "crowd-control"]) == ["Robot", "Crowd-Control"]


def test_output_survives_a_console_that_cannot_show_star_signs(capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The Windows CI console used a charmap code page and crashed printing the star sign."""
    import io

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", errors="strict"))
    cli._use_utf8_output()
    print("6★ Hoshiguma")
    sys.stdout.flush()
    assert "6★".encode() in raw.getvalue()


def test_minutes_option_changes_the_answer(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "Top Operator", "--minutes", "460"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "duration 7:40:00" in out
    assert "nothing guaranteed" in out  # Top Operator only works at nine hours


def test_solve_all_says_when_nobody_matches(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["solve", "Robot", "--all"]) == EXIT_OK  # no robots at nine hours
    assert "no combinations produce anyone" in capsys.readouterr().out


def test_config_path_prints_the_location_without_creating_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["config", "path"]) == EXIT_OK
    expected = tmp_path / "ark-recruit" / "config.toml"
    assert capsys.readouterr().out.strip() == str(expected)
    assert not expected.exists()


def test_config_open_creates_the_file_then_opens_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    assert main(["config", "open"]) == EXIT_OK
    expected = tmp_path / "ark-recruit" / "config.toml"
    assert expected.exists()
    if sys.platform == "win32":
        assert opened == [expected]
    else:
        assert "your editor" in capsys.readouterr().out


# --- data build / data check (what the weekly refresh workflow runs) -------------------------


def upstream(monkeypatch: pytest.MonkeyPatch, pool: RecruitPool) -> None:
    monkeypatch.setattr(cli, "build_from_upstream", lambda ref: pool)


def changed_pool() -> RecruitPool:
    """The bundled pool as if the game had swapped one operator for a new one."""
    pool = load_pool()
    newcomer = dataclasses.replace(pool.operators[0], id="char_new", name="Newcomer")
    operators = (newcomer, *pool.operators[1:])
    return dataclasses.replace(pool, operators=operators, fingerprint="sha256:changed")


def test_data_check_is_quiet_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    upstream(monkeypatch, load_pool())
    assert main(["data", "check"]) == EXIT_OK
    assert "Up to date" in capsys.readouterr().out


def test_data_check_exits_with_the_drift_code_and_names_the_changes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The refresh workflow opens a pull request on exactly exit code 3."""
    upstream(monkeypatch, changed_pool())
    assert main(["data", "check"]) == EXIT_DRIFT == 3
    out = capsys.readouterr().out
    assert "new operators: Newcomer" in out
    assert f"removed operators: {load_pool().operators[0].name}" in out


def test_data_build_writes_a_file_that_loads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upstream(monkeypatch, changed_pool())
    out = tmp_path / "new" / "pool.json"
    assert main(["data", "build", "--output", str(out)]) == EXIT_OK
    written, expected = load_pool(out), changed_pool()
    assert set(written.operators) == set(expected.operators)  # the file is sorted by name
    assert (written.fingerprint, written.tags) == (expected.fingerprint, expected.tags)


def test_failed_download_is_reported_not_raised(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def offline(ref: str) -> RecruitPool:
        raise OSError("no network")

    monkeypatch.setattr(cli, "build_from_upstream", offline)
    assert main(["data", "check"]) == EXIT_ERROR  # not the drift code
    assert "no network" in capsys.readouterr().err


def test_build_from_upstream_downloads_both_tables_at_the_given_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from arknights_recruit import build_pool as bp

    urls: list[str] = []
    seen: list[object] = []

    def fetch(url: str) -> dict[str, str]:
        urls.append(url)
        return {"from": url}

    monkeypatch.setattr(bp, "fetch_json", fetch)
    monkeypatch.setattr(bp, "build_pool", lambda *tables, ref: seen.extend([*tables, ref]))
    bp.build_from_upstream("abc123")
    assert [u.rsplit("/", 1)[1] for u in urls] == ["gacha_table.json", "character_table.json"]
    assert all("/abc123/" in u for u in urls)
    assert seen == [{"from": urls[0]}, {"from": urls[1]}, "abc123"]


# --- scan IMAGE ------------------------------------------------------------------------------


@pytest.mark.parametrize("extra", [[], ["--all"]])
def test_scan_reads_a_screenshot_file(extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    image = FIXTURES / "recruit_1440p_b3aef2e0.webp"
    assert main(["scan", str(image), *extra]) == EXIT_OK
    out = capsys.readouterr().out
    for tag in ("Guard", "Sniper", "Melee", "DP-Recovery", "AoE"):
        assert tag in out


@pytest.mark.parametrize("extra", [[], ["--all"]])
def test_scan_refuses_an_unsure_read(
    extra: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tags = ["Top Operator", "Robot", "Healing", "Defender", "Starter"]
    unsure = ScanResult(tuple(TagDetection(t, 0.3, (0, 0, 9, 9)) for t in tags), screen_found=True)

    class UnsureReader:
        def read(self, frame: object) -> ScanResult:
            return unsure

    monkeypatch.setattr("arknights_recruit.vision.build_reader", lambda pool, cfg: UnsureReader())
    image = FIXTURES / "recruit_1440p_b3aef2e0.webp"
    assert main(["scan", str(image), *extra]) == EXIT_ERROR
    out = capsys.readouterr().out
    assert "Could not read the tags reliably" in out
    assert "Hoshiguma" not in out


def test_scan_of_another_screen_or_a_missing_file_fails_clearly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["scan", str(FIXTURES / "menu_1440p.webp")]) == EXIT_ERROR
    assert "does not look like" in capsys.readouterr().out
    assert main(["scan", str(tmp_path / "nope.png")]) == EXIT_ERROR
    assert "Could not read an image" in capsys.readouterr().err


def test_solve_rejects_zero_minutes_instead_of_using_the_default(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["solve", "--minutes", "0", "Robot"]) == EXIT_ERROR
    assert "minutes must be between" in capsys.readouterr().err
