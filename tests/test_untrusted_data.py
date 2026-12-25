"""Upstream data is treated as hostile: text must be inert and numbers plausible."""

from __future__ import annotations

import dataclasses
import io
import json
import urllib.request
from pathlib import Path

import pytest

from arknights_recruit import build_pool as bp
from arknights_recruit.models import Operator
from arknights_recruit.pool import PoolError, load_pool, pool_to_dict
from arknights_recruit.validate import UntrustedDataError, check_change, validate_pool


@pytest.fixture(scope="module")
def pool():  # type: ignore[no-untyped-def]
    return load_pool()


def with_operator(pool, **changes):  # type: ignore[no-untyped-def]
    ops = list(pool.operators)
    ops[0] = dataclasses.replace(ops[0], **changes)
    return dataclasses.replace(pool, operators=tuple(ops))


def test_bundled_pool_passes(pool) -> None:  # type: ignore[no-untyped-def]
    validate_pool(pool)


@pytest.mark.parametrize(
    "name",
    [
        "Ifrit‮",  # bidi override
        "Ifrit\x1b[31m",  # terminal escape
        "Ifrit\n```\nrm -rf /",  # breaks out of a markdown code fence
        "<script>alert(1)</script>",
        "[click](http://evil.example)",
        "Ifrit`$(id)`",
        "A" * 200,
        "Ifrit; rm -rf",
        "${HOME}",
        "a|b",
        "Ifrit\u2028x",
        "Ifrit\u00a0x",
        " Ifrit",
        "",
        "Ifrit​",  # zero-width space
    ],
)
def test_hostile_operator_names_are_rejected(pool, name: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(UntrustedDataError):
        validate_pool(with_operator(pool, name=name))


def test_real_names_with_punctuation_and_accents_pass(pool) -> None:  # type: ignore[no-untyped-def]
    for name in (
        "Mon3tr",
        "Ch'en",
        "Texas the Omertosa",
        "Nearl the Radiant Knight",
        "Ceobe",
        "Skadi the Corrupting Heart",
        "W",
        "Młynar",
    ):
        validate_pool(with_operator(pool, name=name))


def test_bad_id_rarity_and_foreign_tags_rejected(pool) -> None:  # type: ignore[no-untyped-def]
    for change in (
        {"id": "../../etc/passwd"},
        {"rarity": 9},
        {"tags": frozenset({"Healing", "Not A Tag"})},
    ):
        with pytest.raises(UntrustedDataError):
            validate_pool(with_operator(pool, **change))


def test_duplicate_operator_id_rejected(pool) -> None:  # type: ignore[no-untyped-def]
    ops = list(pool.operators)
    ops[1] = Operator(ops[0].id, ops[1].name, ops[1].rarity, ops[1].tags)
    with pytest.raises(UntrustedDataError):
        validate_pool(dataclasses.replace(pool, operators=tuple(ops)))


def test_implausible_size_rejected(pool) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(UntrustedDataError):
        validate_pool(dataclasses.replace(pool, operators=pool.operators[:5]))


def test_tampered_pool_file_is_refused_at_load(pool, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    data = pool_to_dict(pool)
    data["operators"][0]["name"] = "Evil‮Name"
    path = tmp_path / "pool.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PoolError):
        load_pool(path)


def test_large_churn_is_reported_not_blocked(pool) -> None:  # type: ignore[no-untyped-def]
    smaller = dataclasses.replace(pool, operators=pool.operators[: len(pool.operators) - 40])
    assert check_change(pool, smaller)
    assert not check_change(pool, pool)


@pytest.mark.parametrize(
    "url",
    [
        "http://raw.githubusercontent.com/x/y/z.json",
        "https://evil.example/x.json",
        "file:///etc/passwd",
        "https://raw.githubusercontent.com.evil.example/x.json",
    ],
)
def test_only_https_github_raw_is_downloaded(url: str) -> None:
    with pytest.raises(bp.PoolBuildError):
        bp.fetch_json(url)


def test_json_constants_and_non_objects_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    class Resp:
        def __init__(self, body: bytes) -> None:
            self.body = body

        def read(self, n: int = -1) -> bytes:
            return self.body[:n]

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    def serve(body: bytes) -> None:
        class Opener:
            def open(self, req, timeout=0):  # type: ignore[no-untyped-def]
                return Resp(body)

        monkeypatch.setattr(bp.urllib.request, "build_opener", lambda *h: Opener())

    url = "https://raw.githubusercontent.com/a/b/c.json"
    for body in (b'{"x": NaN}', b"[1, 2]", b"\xff\xfe", b"[" * 100000):
        serve(body)
        with pytest.raises(bp.PoolBuildError):
            bp.fetch_json(url)
    monkeypatch.setattr(bp, "MAX_DOWNLOAD_BYTES", 10)
    serve(b'{"a": "' + b"x" * 50 + b'"}')
    with pytest.raises(bp.PoolBuildError):
        bp.fetch_json(url)


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/x.json",
        "http://raw.githubusercontent.com/a/b/c.json",  # downgraded to plain HTTP
        "https://raw.githubusercontent.com.evil.example/x.json",
        "file:///etc/passwd",
    ],
)
def test_redirects_away_from_the_allowed_host_are_refused(target: str) -> None:
    request = urllib.request.Request("https://raw.githubusercontent.com/a/b/c.json")
    with pytest.raises(bp.PoolBuildError, match="redirect"):
        bp._NoForeignRedirect().redirect_request(request, None, 302, "Found", {}, target)


def test_redirect_within_the_allowed_host_is_followed() -> None:
    request = urllib.request.Request("https://raw.githubusercontent.com/a/b/c.json")
    target = "https://raw.githubusercontent.com/a/b/d.json"
    followed = bp._NoForeignRedirect().redirect_request(request, None, 302, "Found", {}, target)
    assert followed is not None and followed.full_url == target


def test_downloads_use_the_redirect_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """The guard only protects anything if the downloader is really built with it."""
    handlers: list[object] = []

    class Opener:
        def open(self, request, timeout=0):  # type: ignore[no-untyped-def]
            return io.BytesIO(b'{"ok": 1}')

    def build_opener(*given: object) -> Opener:
        handlers.extend(given)
        return Opener()

    monkeypatch.setattr(bp.urllib.request, "build_opener", build_opener)
    assert bp.fetch_json("https://raw.githubusercontent.com/a/b/c.json") == {"ok": 1}
    assert handlers == [bp._NoForeignRedirect]


def test_implausible_numbers_are_rejected(pool) -> None:  # type: ignore[no-untyped-def]
    for change in (
        {"tags": pool.tags[:3]},
        {"max_minutes": 5},
        {"rarity_by_time": {540: (5, 3)}},  # window the wrong way round
        {"rarity_by_time": {9999: (1, 6)}},  # longer than the longest recruitment
        {"special_tags": {"Top Operator": 7}},
    ):
        with pytest.raises(UntrustedDataError):
            validate_pool(dataclasses.replace(pool, **change))


def test_many_changed_tags_are_reported(pool) -> None:  # type: ignore[no-untyped-def]
    changed = dataclasses.replace(pool, tags=pool.tags[5:])
    assert any("tags" in note for note in check_change(pool, changed))


@pytest.mark.parametrize("text", ["not json", '{"schema_version": 1}'])
def test_broken_pool_file_is_a_clear_error(text: str, tmp_path: Path) -> None:
    path = tmp_path / "pool.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(PoolError):
        load_pool(path)
