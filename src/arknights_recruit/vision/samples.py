"""Experimental: keep pictures of tag buttons that have no template yet.

Image templates exist for only some tags. With ``[detection] collect_tag_samples = true`` every
confidently read button whose tag has no template is saved as a small PNG, one folder per tag,
so the missing templates can be built from real screenshots later
(``python scripts/build_templates.py --samples <folder>``). Only the button crop is saved, never
the whole screen, and never more than ``PER_TAG`` pictures of a tag.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

import cv2

log = logging.getLogger(__name__)

PER_TAG = 3  # pictures kept per tag and per image height (a rough stand-in for resolution)
MIN_CONFIDENCE = 0.9  # only buttons the reader is sure about, so the folder name is right


class SampleCollector:
    """Saves button crops of tags without a template under ``<folder>/<Tag>/``."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._counts: dict[tuple[str, int], int] = {}
        self._lock = threading.Lock()

    def offer(self, tag: str, confidence: float, crop: Any) -> bool:
        """Save `crop` (the caller has checked `tag` has no template) if there is room."""
        if confidence < MIN_CONFIDENCE or crop is None or crop.size == 0:
            return False
        height = int(crop.shape[0])
        key = (tag, height)
        with self._lock:
            if key not in self._counts:
                self._counts[key] = len(list((self.folder / tag).glob(f"{height}p-*.png")))
            if self._counts[key] >= PER_TAG:
                return False
            self._counts[key] += 1
        directory = self.folder / tag
        try:
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"{height}p-{time.strftime('%Y%m%d-%H%M%S')}-{self._counts[key]}.png"
            if not cv2.imwrite(str(path), crop):
                raise OSError("imwrite failed")
        except OSError:
            log.warning("Could not save a sample of %s", tag, exc_info=True)
            with self._lock:
                self._counts[key] -= 1
            return False
        log.info("Saved a sample picture of the new tag %s: %s", tag, path)
        return True
