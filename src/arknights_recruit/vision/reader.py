"""ScreenTagReader: find the tag buttons in a frame and read each one."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..models import ScanResult, TagDetection
from .classify import OcrReader, Reading, TemplateBank, canonical, normalize_button
from .grid import find_tag_grid
from .samples import SampleCollector

log = logging.getLogger(__name__)

# With OCR as the main reader, a template only counts when it is a near-exact match: templates
# exist for just some tags and always name their nearest neighbour, so a loose match is a guess.
STRICT_TEMPLATE_SIMILARITY = 0.93


class ScreenTagReader:
    """Reads each button with OCR snapped to the fixed vocabulary, templates as a second opinion.

    With the in-process engine the buttons are read one after another (a few ms each); the slower
    command-line fallback runs them in parallel. When OCR is not installed the
    template bank is the only reader and is judged on its own, more lenient, terms.
    """

    def __init__(
        self,
        bank: TemplateBank,
        ocr: OcrReader | None = None,
        vocabulary: Iterable[str] | None = None,
        collector: SampleCollector | None = None,
    ) -> None:
        self.bank = bank
        self.collector = collector
        self.ocr = ocr
        # Reads are reported in the vocabulary's spelling (ASCII hyphens, as the pool uses).
        self._spelling = {canonical(t): t for t in vocabulary or ()}

    def _template(self, crop: Any) -> Reading:
        image = normalize_button(crop)
        if image is None:
            return Reading(None, 0.0, "template")
        strict = self.ocr is not None and self.ocr.available
        return self.bank.classify(image, STRICT_TEMPLATE_SIMILARITY if strict else 0.80)

    def _read_button(self, crop: Any) -> Reading:
        ocr = self.ocr.classify(crop) if self.ocr is not None and self.ocr.available else None
        template = self._template(crop)
        if ocr is not None and ocr.tag is not None:
            if template.tag == ocr.tag:
                return Reading(ocr.tag, max(ocr.confidence, template.confidence), "ocr+template")
            if ocr.confidence >= 0.9 or template.tag is None:
                return ocr  # exact text, or nothing to argue with it
            # OCR is unsure and a near-exact template disagrees: trust the image match.
            return template if template.confidence > ocr.confidence else ocr
        return template

    def read(self, frame: Any) -> ScanResult:
        grid = find_tag_grid(frame)
        if grid is None:
            return ScanResult((), screen_found=False)
        crops = []
        for cell in grid.buttons:
            x, y, w, h = cell.box
            crops.append((cell, frame[max(y, 0) : y + h, max(x, 0) : x + w]))
        if self.ocr is not None and self.ocr.parallel:
            with ThreadPoolExecutor(max_workers=max(len(crops), 1)) as executor:
                readings = list(executor.map(lambda item: self._read_button(item[1]), crops))
        else:  # in-process OCR takes ~4 ms per button; threads would only add overhead
            readings = [self._read_button(crop) for _, crop in crops]
        detections: list[TagDetection] = []
        for (cell, crop), reading in zip(crops, readings, strict=True):
            if reading.tag is None:
                log.warning("Could not read the tag in button %d", cell.index)
                detections.append(TagDetection("?", 0.0, cell.box))
                continue
            log.debug(
                "Button %d: %s (%.2f via %s)",
                cell.index,
                reading.tag,
                reading.confidence,
                reading.method,
            )
            tag = self._spelling.get(reading.tag, reading.tag)
            if self.collector is not None:
                self._collect(reading, crop)
            detections.append(TagDetection(tag, reading.confidence, cell.box))
        return ScanResult(tuple(detections), screen_found=True)

    def _collect(self, reading: Reading, crop: Any) -> None:
        """Experimental sample collection; never lets a disk problem break a scan."""
        try:
            if self.collector is not None and reading.tag and reading.tag not in self.bank.tags:
                self.collector.offer(
                    self._spelling.get(reading.tag, reading.tag), reading.confidence, crop
                )
        except Exception:
            log.exception("Sample collection failed")
