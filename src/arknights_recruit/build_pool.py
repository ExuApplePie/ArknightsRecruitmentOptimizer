"""Distil the game's `gacha_table.json` + `character_table.json` into a slim recruit pool.

The upstream tables are large (the character table is ~20 MB) and change shape from time to
time. This module is the single place that understands them. It fails loudly on anything it
cannot resolve, because a silently wrong pool would give wrong recruitment advice.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from .models import Operator, RecruitPool
from .pool import SCHEMA_VERSION, PoolError, compute_fingerprint
from .validate import validate_pool

log = logging.getLogger(__name__)

UPSTREAM_REPO = "ArknightsAssets/ArknightsGamedata"
UPSTREAM_REF = "master"
UPSTREAM_DIR = "en/gamedata/excel"
GACHA_FILE = "gacha_table.json"
CHARACTER_FILE = "character_table.json"

PROFESSION_TAG = {
    "PIONEER": "Vanguard",
    "WARRIOR": "Guard",
    "SNIPER": "Sniper",
    "TANK": "Defender",
    "MEDIC": "Medic",
    "SUPPORT": "Supporter",
    "CASTER": "Caster",
    "SPECIAL": "Specialist",
}
POSITION_TAG = {"MELEE": "Melee", "RANGED": "Ranged"}


class PoolBuildError(PoolError):
    """The upstream data did not have the shape this builder understands."""


def raw_url(name: str, ref: str = UPSTREAM_REF) -> str:
    return f"https://raw.githubusercontent.com/{UPSTREAM_REPO}/{ref}/{UPSTREAM_DIR}/{name}"


ALLOWED_HOSTS = frozenset({"raw.githubusercontent.com"})
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024  # the real character table is ~20 MB


class _NoForeignRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse to be bounced to a host we did not choose."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise PoolBuildError(f"Refusing redirect to {newurl!r}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _reject_constant(name: str) -> Any:
    raise PoolBuildError(f"Non-standard JSON constant {name!r} in upstream data")


def fetch_json(url: str, timeout: float = 120.0) -> dict[str, Any]:
    """Download a JSON object from an allowed host, with size, encoding and shape limits."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
        raise PoolBuildError(f"Refusing to download from {url!r}")
    log.info("Downloading %s", url)
    request = urllib.request.Request(url, headers={"User-Agent": "arknights-recruit"})
    opener = urllib.request.build_opener(_NoForeignRedirect)
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(raw) > MAX_DOWNLOAD_BYTES:
        raise PoolBuildError(f"{url} is larger than {MAX_DOWNLOAD_BYTES} bytes")
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise PoolBuildError(f"{url} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise PoolBuildError(f"{url} did not contain a JSON object")
    return data


def _norm(name: str) -> str:
    """Comparable form of an operator name: accents, case, quotes and spacing removed."""
    decomposed = unicodedata.normalize("NFKD", name)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^0-9a-z]", "", stripped.casefold())


def parse_recruit_detail(text: str) -> dict[int, list[str]]:
    """Parse the in-game 'All Possible Operators' list into {star: [names]}."""
    marker = "All Possible Operators"
    if marker not in text:
        raise PoolBuildError("recruitDetail no longer contains the operator list.")
    body = text.split(marker, 1)[1]
    result: dict[int, list[str]] = defaultdict(list)
    for block in re.split(r"\n-{5,}\n", body):
        match = re.search(r"(★+)\s*\n(.*)", block, re.S)
        if not match:
            continue
        stars = len(match.group(1))
        names_text = re.sub(r"<[^>]+>", "", match.group(2))
        result[stars].extend(n.strip() for n in names_text.split(" / ") if n.strip())
    if not result:
        raise PoolBuildError("Could not find any operator names in recruitDetail.")
    return dict(result)


def _stars(rarity: str) -> int:
    match = re.fullmatch(r"TIER_(\d)", rarity)
    if not match:
        raise PoolBuildError(f"Unexpected rarity value {rarity!r}.")
    return int(match.group(1))


@dataclass(frozen=True, slots=True)
class _Source:
    repo: str
    ref: str

    def as_dict(self) -> dict[str, str]:
        return {"repo": self.repo, "ref": self.ref, "dir": UPSTREAM_DIR}


def build_pool(
    gacha: dict[str, Any],
    characters: dict[str, Any],
    *,
    ref: str = UPSTREAM_REF,
    check_size: bool = True,
) -> RecruitPool:
    """Build a pool from already-loaded upstream tables (`check_size=False` for tiny test data)."""
    try:
        game_tags = {int(t["tagId"]): str(t["tagName"]) for t in gacha["gachaTags"]}
        rarity_table = gacha["recruitRarityTable"]
        special_raw = gacha["specialTagRarityTable"]
        detail = gacha["recruitDetail"]
        max_minutes = int(gacha["recruitPool"]["recruitConstants"]["maxRecruitTime"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PoolBuildError(f"gacha_table.json is missing an expected field: {exc!r}") from exc

    # 0-based tier indices in the game data -> 1..6 stars.
    special_tags: dict[str, int] = {}
    for tag_id, tiers in special_raw.items():
        name = game_tags.get(int(tag_id))
        if name is None or len(tiers) != 1:
            raise PoolBuildError(f"Cannot interpret specialTagRarityTable entry {tag_id}: {tiers}")
        special_tags[name] = int(tiers[0]) + 1

    rarity_by_time = {
        int(minutes): (int(r["rarityStart"]) + 1, int(r["rarityEnd"]) + 1)
        for minutes, r in rarity_table.items()
    }

    # Index obtainable operators by normalised name.
    by_name: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for char_id, char in characters.items():
        if not char_id.startswith("char_") or char.get("isNotObtainable"):
            continue
        by_name[_norm(char["name"])].append((char_id, char))

    operators: list[Operator] = []
    problems: list[str] = []
    for stars, names in sorted(parse_recruit_detail(detail).items()):
        for name in names:
            candidates = [
                (cid, ch)
                for cid, ch in by_name.get(_norm(name), [])
                if _stars(ch["rarity"]) == stars
            ]
            if len(candidates) != 1:
                problems.append(f"{name!r} ({stars}★): {len(candidates)} matches")
                continue
            char_id, char = candidates[0]
            try:
                tags = {PROFESSION_TAG[char["profession"]], POSITION_TAG[char["position"]]}
            except KeyError as exc:
                problems.append(f"{name!r}: unknown profession/position {exc}")
                continue
            tags.update(char.get("tagList") or [])
            tags.update(
                tag for tag, special_stars in special_tags.items() if special_stars == stars
            )
            operators.append(Operator(char_id, char["name"], stars, frozenset(tags)))
    if problems:
        raise PoolBuildError("Could not resolve recruitable operators:\n  " + "\n  ".join(problems))

    used = {tag for op in operators for tag in op.tags}
    unknown = used - set(game_tags.values())
    if unknown:
        raise PoolBuildError(f"Operators carry tags the game does not define: {sorted(unknown)}")
    live_tags = tuple(sorted(used))
    unused = tuple(sorted(set(game_tags.values()) - used))
    ops = tuple(sorted(operators, key=lambda o: (-o.rarity, o.name)))
    pool = RecruitPool(
        schema_version=SCHEMA_VERSION,
        fingerprint=compute_fingerprint(live_tags, rarity_by_time, special_tags, ops),
        source=_Source(UPSTREAM_REPO, ref).as_dict(),
        tags=live_tags,
        unused_tags=unused,
        rarity_by_time=rarity_by_time,
        special_tags=special_tags,
        operators=ops,
        max_minutes=max_minutes,
    )
    validate_pool(pool, check_size=check_size)
    return pool


def build_from_upstream(ref: str = UPSTREAM_REF) -> RecruitPool:
    """Download the two upstream tables and build a pool."""
    gacha = fetch_json(raw_url(GACHA_FILE, ref))
    characters = fetch_json(raw_url(CHARACTER_FILE, ref))
    return build_pool(gacha, characters, ref=ref)
