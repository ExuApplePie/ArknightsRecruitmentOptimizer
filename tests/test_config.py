from __future__ import annotations

from pathlib import Path

import pytest

from arknights_recruit.config import (
    DEFAULT_CONFIG_TEXT,
    Config,
    ConfigError,
    load_config,
    parse_config,
)


def test_defaults_are_valid() -> None:
    cfg = (
        load_config(Path("/nonexistent/but/default/path/is/fine/config.toml"))
        if False
        else Config()
    )
    assert cfg.solver.minutes == 540
    assert cfg.hotkeys.scan == "ctrl+alt+r"


def test_shipped_default_text_parses_to_the_defaults() -> None:
    assert parse_config(DEFAULT_CONFIG_TEXT) == Config()


def test_values_override_defaults() -> None:
    cfg = parse_config('[overlay]\ncorner = "bottom-left"\nopacity = 1\n[solver]\nminutes = 460\n')
    assert cfg.overlay.corner == "bottom-left"
    assert cfg.overlay.opacity == 1.0  # ints are accepted for float settings
    assert cfg.solver.minutes == 460
    assert cfg.solver.robot_one_star is True  # untouched default


@pytest.mark.parametrize(
    "text",
    [
        '[overlay]\ncorner = "middle"',
        "[overlay]\nopacity = 0.0",
        "[overlay]\nmax_rows = 0",
        "[solver]\nminutes = 5",
        "[solver]\nminutes = 600",
        "[solver]\nmin_guaranteed_stars = 9",
        '[logging]\nlevel = "LOUD"',
        '[solver]\nminutes = "nine"',
        "[solver]\nrobot_one_star = 1",  # bool expected, int given
        '[hotkeys]\nscan = "ctrl+alt+r"\nquit = "ctrl+alt+r"',
        '[hotkeys]\nscan = "ctrl+banana"',
        "this is = not [valid toml",
    ],
)
def test_invalid_settings_are_rejected(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_config(text)


def test_unknown_keys_are_ignored_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    cfg = parse_config('[overlay]\ncolour = "red"\n[mystery]\nx = 1\n')
    assert cfg == Config()
    assert "colour" in caplog.text and "mystery" in caplog.text


def test_single_key_hotkeys_warn(caplog: pytest.LogCaptureFixture) -> None:
    parse_config('[hotkeys]\nscan = "1"\n')
    assert "single key" in caplog.text


def test_explicit_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "nope.toml")


def test_load_config_reads_a_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[solver]\nmin_guaranteed_stars = 5\n", encoding="utf-8")
    assert load_config(path).solver.min_guaranteed_stars == 5
