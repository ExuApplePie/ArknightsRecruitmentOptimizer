"""Finding and reading the recruitment tags in a screenshot of the game."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..config import Config
    from ..models import RecruitPool
    from .reader import ScreenTagReader


def build_reader(pool: RecruitPool, cfg: Config) -> ScreenTagReader:
    """Create the tag reader: in-process Tesseract snapped to the fixed tag list, templates as backup."""
    from .classify import OcrReader, TemplateBank
    from .reader import ScreenTagReader
    from .tags import ALL_TAGS

    del pool  # the vocabulary is the fixed ALL_TAGS list, not derived from the pool
    bank = TemplateBank.load().restricted_to(ALL_TAGS)
    ocr = OcrReader(ALL_TAGS, cfg.detection.tesseract_dir)
    ocr.warm_up()
    collector = None
    if cfg.detection.collect_tag_samples:  # experimental
        from ..config import config_dir
        from .samples import SampleCollector

        collector = SampleCollector(config_dir() / "tag_samples")
        log.info("Collecting pictures of tags without a template in %s", collector.folder)
    return ScreenTagReader(bank, ocr, vocabulary=ALL_TAGS, collector=collector)
