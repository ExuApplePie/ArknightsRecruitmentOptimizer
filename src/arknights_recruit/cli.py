"""Command line entry point: ``ark-recruit <command>``."""

from __future__ import annotations

import argparse
import difflib
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .build_pool import UPSTREAM_REF, PoolBuildError, build_from_upstream
from .config import (
    ConfigError,
    LoggingConfig,
    default_config_path,
    ensure_config_file,
    load_config,
    set_setting,
)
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

    run = sub.add_parser("run", help="start the overlay and wait for the hotkey (default)")
    run.add_argument(
        "--recordable",
        action="store_true",
        help="let screen recorders and screenshots see the overlay (keep it off the tags)",
    )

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
    check = data_sub.add_parser(
        "check", help=f"exit {EXIT_DRIFT} if the bundled data is out of date"
    )
    check.add_argument("--ref", default=UPSTREAM_REF)

    sub.add_parser(
        "doctor",
        help="check the install: settings, hotkeys, text recognition (exit 1 if OCR is slow/missing)",
    )
    config = sub.add_parser("config", help="create or locate the settings file")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("path", help="print where the settings file lives")
    config_sub.add_parser("init", help="write a commented settings file if none exists")
    config_sub.add_parser("open", help="open the settings file in your editor (creating it)")
    set_ = config_sub.add_parser("set", help="change one setting, e.g. hotkeys.scan ctrl+shift+s")
    set_.add_argument("key", help="section.key, for example hotkeys.scan")
    set_.add_argument("value", help="new value; hotkeys look like ctrl+alt+r")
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
    minutes = cfg.solver.minutes if args.minutes is None else args.minutes
    _print_solution(
        pool, tags, minutes, args.all, cfg.solver.min_guaranteed_stars, cfg.solver.robot_one_star
    )
    return EXIT_OK


def _cmd_data(args: argparse.Namespace) -> int:
    pool = build_from_upstream(args.ref)
    if args.data_command == "build":
        out = args.output or Path(__file__).parent / "data" / "recruit_pool.json"
        for note in check_change(load_pool(), pool):
            print(f"Note: {note}. Worth a look in the diff.", file=sys.stderr)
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
    if args.config_command == "set":
        path, _ = ensure_config_file(path)
        updated = set_setting(path.read_text(encoding="utf-8"), args.key, args.value)
        path.write_text(updated, encoding="utf-8")
        print(f"Set {args.key} in {path}. Restart the app for it to take effect.")
        return EXIT_OK
    path, created = ensure_config_file(path)
    if args.config_command == "open":
        print(f"Opening {path}. Restart the app after saving.")
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opens the user's own settings file
        else:
            print("Open it with your editor.")
        return EXIT_OK
    print(f"Wrote {path}" if created else f"{path} already exists; leaving it alone.")
    return EXIT_OK


def _cmd_doctor(args: argparse.Namespace) -> int:
    from .vision.classify import OcrReader, TemplateBank
    from .vision.tags import ALL_TAGS
    from .vision.tesseract_api import locate

    cfg = load_config(args.config)
    path = args.config or default_config_path()
    print(f"arknights-recruit {__version__}")
    print(f"settings file : {path} ({'exists' if path.exists() else 'not created yet'})")
    print(
        f"hotkeys       : scan {cfg.hotkeys.scan}, watch {cfg.hotkeys.toggle_watch}, "
        f"toggle {cfg.hotkeys.toggle_overlay}, "
        f"quit {cfg.hotkeys.quit}"
    )
    print(
        f"image templates: {len(TemplateBank.load().restricted_to(ALL_TAGS).tags)} of {len(ALL_TAGS)} tags"
    )
    found = locate([cfg.detection.tesseract_dir])
    print(f"tesseract     : {found[0].parent if found else 'not found'}")
    ocr = OcrReader(ALL_TAGS, cfg.detection.tesseract_dir)
    print(f"text reading  : {ocr.backend}")
    if ocr.backend == "in-process":
        print("OK: fast in-process OCR is active (a scan takes well under 0.1 s).")
        return EXIT_OK
    print(
        "PROBLEM: in-process OCR is not available. Scans will be slow or limited to tags with "
        "an image template. Install Tesseract or set [detection] tesseract_dir."
    )
    return EXIT_ERROR


def _cmd_run_or_scan(args: argparse.Namespace) -> int:
    # Imported lazily: these need OpenCV and, for `run`, Windows-only packages.
    from . import runtime

    cfg = load_config(args.config)
    pool = load_pool()
    if args.command == "scan":
        return runtime.scan_image(args.image, pool, cfg, show_all=args.all)
    # A bare `ark-recruit` has no run subparser, so the attribute may be missing.
    return runtime.run_live(pool, cfg, recordable=getattr(args, "recordable", False))


def _use_utf8_output() -> None:
    """Star signs and en dashes must not crash a console whose code page cannot show them."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _use_utf8_output()
    args = _parser().parse_args(argv)
    command = args.command or "run"
    args.command = command
    try:
        if command == "config":  # these create or edit the file, so it may not exist yet
            setup_logging(LoggingConfig(), verbose=args.verbose)
            return _cmd_config(args)
        cfg = load_config(args.config)
        setup_logging(cfg.logging, verbose=args.verbose)
        if command == "doctor":
            return _cmd_doctor(args)
        if command == "solve":
            return _cmd_solve(args)
        if command == "data":
            return _cmd_data(args)
        return _cmd_run_or_scan(args)
    except (ConfigError, PoolError, PoolBuildError, ValueError, OSError) as exc:
        log.debug("command failed", exc_info=True)
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
