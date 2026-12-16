"""Command line entry point: ``ark-recruit <command>``."""

from __future__ import annotations

import argparse
import difflib
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .build_pool import UPSTREAM_REF, PoolBuildError, build_from_upstream
from .config import DEFAULT_CONFIG_TEXT, ConfigError, default_config_path, load_config
from .logging_setup import setup_logging
from .models import RecruitPool
from .pool import PoolError, load_pool, save_pool
from .rows import build_rows
from .solver import all_combos, format_operators, highlights
from .validate import check_change

log = logging.getLogger("arknights_recruit.cli")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_DRIFT = 3  # `data check` found the bundled pool out of date


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ark-recruit",
        description="Read Arknights recruitment tags and show the best combinations.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="debug logging")
    parser.add_argument("--config", type=Path, help="path to a config.toml")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("run", help="start the overlay and wait for the hotkey (default)")

    scan = sub.add_parser("scan", help="read tags from a screenshot file instead of the live game")
    scan.add_argument("image", type=Path)
    scan.add_argument(
        "--all", action="store_true", help="list every combination, not just highlights"
    )

    solve = sub.add_parser("solve", help="show combinations for tags you type in")
    solve.add_argument("tags", nargs="+", help='e.g. "Top Operator" Robot Healing Support Defender')
    solve.add_argument("--minutes", type=int, help="recruitment duration (default from config)")
    solve.add_argument(
        "--all", action="store_true", help="list every combination, not just highlights"
    )

    data = sub.add_parser("data", help="build or check the bundled recruitment data")
    data_sub = data.add_subparsers(dest="data_command", required=True)
    build = data_sub.add_parser("build", help="download game data and write recruit_pool.json")
    build.add_argument("--output", type=Path, help="where to write (default: the bundled file)")
    build.add_argument("--ref", default=UPSTREAM_REF, help="upstream git ref (default: master)")
    build.add_argument("--force", action="store_true", help="accept an unusually large change")
    check = data_sub.add_parser(
        "check", help=f"exit {EXIT_DRIFT} if the bundled data is out of date"
    )
    check.add_argument("--ref", default=UPSTREAM_REF)

    config = sub.add_parser("config", help="create or locate the settings file")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("path", help="print where the settings file lives")
    config_sub.add_parser("init", help="write a commented settings file if none exists")
    return parser


def resolve_tags(pool: RecruitPool, names: Sequence[str]) -> list[str]:
    """Match user-typed tags to real ones, ignoring case and fixing near misses."""
    lookup = {t.casefold(): t for t in pool.tags}
    resolved: list[str] = []
    for name in names:
        hit = lookup.get(name.casefold())
        if hit is None:
            close = difflib.get_close_matches(name.casefold(), list(lookup), n=1, cutoff=0.7)
            if not close:
                raise ValueError(f"Unknown tag {name!r}. Known tags: {', '.join(pool.tags)}")
            hit = lookup[close[0]]
            log.info("Interpreting %r as %r", name, hit)
        resolved.append(hit)
    return resolved


def print_all(pool: RecruitPool, tags: list[str], minutes: int) -> None:
    """Every useful combination, best guaranteed rarity first."""
    results = sorted(all_combos(pool, tags, minutes), key=lambda r: (-r.min_rarity, r.tags))
    for result in results:
        names = format_operators(result.operators)
        print(f"  {result.min_rarity}★+  {' + '.join(result.tags)}: {names}")
    if not results:
        print("  no combinations produce anyone")


def _print_solution(
    pool: RecruitPool, tags: list[str], minutes: int, show_all: bool, stars: int, robots: bool
) -> None:
    print(f"Tags: {', '.join(tags)}   (duration {minutes // 60}:{minutes % 60:02d}:00)")
    if show_all:
        print_all(pool, tags, minutes)
        return
    found = highlights(
        pool, tags, minutes=minutes, min_guaranteed_stars=stars, include_robot_one_star=robots
    )
    rows = build_rows(found, max_rows=1000, max_names=1000)
    for row in rows:
        print(f"  [{row.kind}] {row.heading}: {row.detail}")
    if not rows:
        print("  nothing guaranteed 4★+ or robot-1★ here")


def _cmd_solve(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    pool = load_pool()
    tags = resolve_tags(pool, args.tags)
    if len(tags) > 5:
        raise ValueError("A recruitment slot has at most 5 tags.")
    minutes = args.minutes or cfg.solver.minutes
    _print_solution(
        pool, tags, minutes, args.all, cfg.solver.min_guaranteed_stars, cfg.solver.robot_one_star
    )
    return EXIT_OK


def _cmd_data(args: argparse.Namespace) -> int:
    pool = build_from_upstream(args.ref)
    if args.data_command == "build":
        out = args.output or Path(__file__).parent / "data" / "recruit_pool.json"
        reasons = check_change(load_pool(), pool)
        if reasons and not args.force:
            print(
                "Refusing to write: "
                + "; ".join(reasons)
                + ". Check upstream, then re-run with --force.",
                file=sys.stderr,
            )
            return EXIT_ERROR
        save_pool(pool, out)
        print(
            f"Wrote {out}: {len(pool.operators)} operators, {len(pool.tags)} tags, "
            f"fingerprint {pool.fingerprint[:23]}"
        )
        return EXIT_OK
    bundled = load_pool()
    if bundled.fingerprint == pool.fingerprint:
        print(f"Up to date ({bundled.fingerprint[:23]}).")
        return EXIT_OK
    added = {o.name for o in pool.operators} - {o.name for o in bundled.operators}
    removed = {o.name for o in bundled.operators} - {o.name for o in pool.operators}
    print("Bundled recruitment data is OUT OF DATE.")
    print(f"  bundled : {bundled.fingerprint[:23]}  ({len(bundled.operators)} operators)")
    print(f"  upstream: {pool.fingerprint[:23]}  ({len(pool.operators)} operators)")
    if added:
        print(f"  new operators: {', '.join(sorted(added))}")
    if removed:
        print(f"  removed operators: {', '.join(sorted(removed))}")
    print("Run `ark-recruit data build` and review the diff.")
    return EXIT_DRIFT


def _cmd_config(args: argparse.Namespace) -> int:
    path = args.config or default_config_path()
    if args.config_command == "path":
        print(path)
        return EXIT_OK
    if path.exists():
        print(f"{path} already exists; leaving it alone.")
        return EXIT_OK
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    print(f"Wrote {path}")
    return EXIT_OK


def _cmd_run_or_scan(args: argparse.Namespace) -> int:
    # Imported lazily: these need OpenCV and, for `run`, Windows-only packages.
    from . import runtime

    cfg = load_config(args.config)
    pool = load_pool()
    if args.command == "scan":
        return runtime.scan_image(args.image, pool, cfg, show_all=args.all)
    return runtime.run_live(pool, cfg)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    command = args.command or "run"
    args.command = command
    try:
        cfg = load_config(args.config)
        setup_logging(cfg.logging, verbose=args.verbose)
        if command == "solve":
            return _cmd_solve(args)
        if command == "data":
            return _cmd_data(args)
        if command == "config":
            return _cmd_config(args)
        return _cmd_run_or_scan(args)
    except (ConfigError, PoolError, PoolBuildError, ValueError, OSError) as exc:
        log.debug("command failed", exc_info=True)
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
