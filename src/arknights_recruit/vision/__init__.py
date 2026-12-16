"""Finding and reading the recruitment tags in a screenshot of the game."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config import Config
    from ..models import RecruitPool
    from .reader import ScreenTagReader


def build_reader(pool: RecruitPool, cfg: Config) -> ScreenTagReader:
    """Create the tag reader: bundled templates first, Tesseract (if present) for unknown tags."""
    from .classify import OcrReader, TemplateBank
    from .reader import ScreenTagReader

    del cfg  # reserved for future detection options
    return ScreenTagReader(TemplateBank.load(), OcrReader(pool.tags))
