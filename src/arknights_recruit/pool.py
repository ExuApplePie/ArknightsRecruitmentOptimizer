"""Loading, saving and fingerprinting the slim recruitment pool."""

from __future__ import annotations

import hashlib
import json
import logging
from importlib import resources
from pathlib import Path
from typing import Any

from .models import Operator, RecruitPool

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
DEFAULT_POOL_FILE = "recruit_pool.json"


class PoolError(RuntimeError):
    """The pool file is missing, unreadable or from an incompatible schema."""


def compute_fingerprint(
    tags: tuple[str, ...],
    rarity_by_time: dict[int, tuple[int, int]],
    special_tags: dict[str, int],
    operators: tuple[Operator, ...],
) -> str:
    """Hash of everything that changes which operator a tag combination can give.

    Deliberately excludes metadata such as when or from where the pool was built, so
    rebuilding from unchanged game data yields the same fingerprint.
    """
    canonical = {
        "tags": sorted(tags),
        "rarity_by_time": {str(k): list(v) for k, v in sorted(rarity_by_time.items())},
        "special_tags": dict(sorted(special_tags.items())),
        "operators": [
            {"name": op.name, "rarity": op.rarity, "tags": sorted(op.tags)}
            for op in sorted(operators, key=lambda o: (o.name, o.id))
        ],
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(blob.encode("utf-8")).hexdigest()


def pool_to_dict(pool: RecruitPool) -> dict[str, Any]:
    return {
        "schema_version": pool.schema_version,
        "fingerprint": pool.fingerprint,
        "source": pool.source,
        "max_minutes": pool.max_minutes,
        "tags": list(pool.tags),
        "unused_tags": list(pool.unused_tags),
        "special_tags": pool.special_tags,
        "rarity_by_time": {str(m): list(r) for m, r in sorted(pool.rarity_by_time.items())},
        "operators": [
            {"id": op.id, "name": op.name, "rarity": op.rarity, "tags": sorted(op.tags)}
            for op in sorted(pool.operators, key=lambda o: (-o.rarity, o.name))
        ],
    }


def pool_from_dict(data: dict[str, Any]) -> RecruitPool:
    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        raise PoolError(f"Unsupported pool schema {version!r}; expected {SCHEMA_VERSION}.")
    try:
        operators = tuple(
            Operator(o["id"], o["name"], int(o["rarity"]), frozenset(o["tags"]))
            for o in data["operators"]
        )
        return RecruitPool(
            schema_version=version,
            fingerprint=data["fingerprint"],
            source=dict(data.get("source", {})),
            tags=tuple(data["tags"]),
            unused_tags=tuple(data.get("unused_tags", ())),
            rarity_by_time={
                int(m): (int(r[0]), int(r[1])) for m, r in data["rarity_by_time"].items()
            },
            special_tags={k: int(v) for k, v in data["special_tags"].items()},
            operators=operators,
            max_minutes=int(data.get("max_minutes", 540)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PoolError(f"Malformed pool file: {exc!r}") from exc


def save_pool(pool: RecruitPool, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(pool_to_dict(pool), indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    log.info("Wrote pool %s (%d operators)", path, len(pool.operators))


def load_pool(path: Path | None = None) -> RecruitPool:
    """Load the pool from `path`, or the copy bundled with the package."""
    try:
        if path is None:
            text = (
                resources.files("arknights_recruit")
                .joinpath("data", DEFAULT_POOL_FILE)
                .read_text(encoding="utf-8")
            )
        else:
            text = path.read_text(encoding="utf-8")
        pool = pool_from_dict(json.loads(text))
        from .validate import validate_pool

        validate_pool(pool)
    except (OSError, json.JSONDecodeError) as exc:
        raise PoolError(f"Could not read recruitment pool: {exc}") from exc
    log.debug("Loaded pool %s with %d operators", pool.fingerprint[:19], len(pool.operators))
    return pool
