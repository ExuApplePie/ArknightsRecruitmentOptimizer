from __future__ import annotations

from pathlib import Path

import pytest

from arknights_recruit.config import (
    DEFAULT_CONFIG_TEXT,
    Config,
    ConfigError,
    load_config,
    parse_config,
    set_setting,
)


def test_defaults_are_valid() -> None:
    cfg = Config()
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


# --- editing settings from the command line (how a packaged exe user changes hotkeys) -------


def test_set_setting_changes_a_hotkey_and_keeps_the_comment() -> None:
    from arknights_recruit.config import DEFAULT_CONFIG_TEXT, parse_config, set_setting

    updated = set_setting(DEFAULT_CONFIG_TEXT, "hotkeys.scan", "ctrl+shift+s")
    assert parse_config(updated).hotkeys.scan == "ctrl+shift+s"
    assert parse_config(updated).hotkeys.quit == "ctrl+alt+q"  # others untouched
    assert 'corner = "top-right"        # top-left' in updated  # unrelated comments survive


def test_set_setting_keeps_a_trailing_comment_on_the_changed_line() -> None:
    from arknights_recruit.config import DEFAULT_CONFIG_TEXT, parse_config, set_setting

    updated = set_setting(DEFAULT_CONFIG_TEXT, "overlay.corner", "bottom-left")
    assert parse_config(updated).overlay.corner == "bottom-left"
    assert "# top-left, top-right" in updated


def test_set_setting_parses_numbers_and_booleans_as_toml() -> None:
    from arknights_recruit.config import DEFAULT_CONFIG_TEXT, parse_config, set_setting

    updated = set_setting(DEFAULT_CONFIG_TEXT, "overlay.opacity", "0.5")
    updated = set_setting(updated, "detection.auto_scan", "true")
    cfg = parse_config(updated)
    assert cfg.overlay.opacity == 0.5 and cfg.detection.auto_scan is True


def test_set_setting_adds_a_missing_key_and_a_missing_section() -> None:
    from arknights_recruit.config import parse_config, set_setting

    assert parse_config(set_setting("", "hotkeys.scan", "f9")).hotkeys.scan == "f9"
    assert parse_config(set_setting("[hotkeys]\n", "hotkeys.quit", "ctrl+alt+x")).hotkeys.quit == (
        "ctrl+alt+x"
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("hotkeys.scan", "ctrl+alt+"),  # not a valid combination
        ("hotkeys.scan", "ctrl+alt+h"),  # collides with toggle_overlay
        ("overlay.corner", "middle"),
        ("scan", "x"),  # not section.key
    ],
)
def test_set_setting_rejects_invalid_results(key: str, value: str) -> None:
    from arknights_recruit.config import DEFAULT_CONFIG_TEXT, ConfigError, set_setting

    with pytest.raises(ConfigError):
        set_setting(DEFAULT_CONFIG_TEXT, key, value)


def test_config_set_command_edits_the_file(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    from arknights_recruit.cli import main
    from arknights_recruit.config import load_config

    path = tmp_path / "config.toml"
    assert main(["--config", str(path), "config", "set", "hotkeys.scan", "ctrl+shift+s"]) == 0
    assert load_config(path).hotkeys.scan == "ctrl+shift+s"
    assert main(["--config", str(path), "config", "set", "hotkeys.scan", "ctrl+alt+"]) == 1
    assert load_config(path).hotkeys.scan == "ctrl+shift+s"  # a bad value never reaches the file


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("hotkeys.scna", "ctrl+alt+x"),
        ("hotkey.scan", "ctrl+alt+x"),
        ("window.title_regex", "("),
        ("hotkeys.quit", "alt+ctrl+r"),  # the scan hotkey with its modifiers reordered
    ],
)
def test_config_set_refuses_settings_that_would_not_work(key: str, value: str) -> None:
    with pytest.raises(ConfigError):
        set_setting(DEFAULT_CONFIG_TEXT, key, value)
