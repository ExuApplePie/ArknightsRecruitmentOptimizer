"""Logging to the console and a rotating file, so problems can be reported with evidence."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

from .config import LoggingConfig, config_dir

FILE_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
CONSOLE_FORMAT = "%(levelname)s: %(message)s"


def default_log_path() -> Path:
    return config_dir() / "ark-recruit.log"


def setup_logging(
    cfg: LoggingConfig, *, verbose: int = 0, log_file: Path | None = None
) -> Path | None:
    """Configure the root logger. Returns the log file path, or None if file logging failed."""
    level = logging.DEBUG if verbose >= 1 else getattr(logging, cfg.level.upper())
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(FILE_FORMAT)
    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(FILE_FORMAT if verbose else CONSOLE_FORMAT))
    root.addHandler(console)

    path = log_file or (Path(cfg.file) if cfg.file else default_log_path())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        rotating = logging.handlers.RotatingFileHandler(
            path, maxBytes=512_000, backupCount=3, encoding="utf-8"
        )
        rotating.setFormatter(formatter)
        root.addHandler(rotating)
    except OSError as exc:
        logging.getLogger(__name__).warning("File logging disabled (%s): %s", path, exc)
        return None
    return path
