from __future__ import annotations

from pathlib import Path

import pytest

from arknights_recruit.cli import EXIT_ERROR, EXIT_OK, main, resolve_tags
from arknights_recruit.pool import load_pool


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
    import sys

    from arknights_recruit import cli

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", errors="strict"))
    cli._use_utf8_output()
    print("6★ Hoshiguma")
    sys.stdout.flush()
    assert "6★".encode() in raw.getvalue()
