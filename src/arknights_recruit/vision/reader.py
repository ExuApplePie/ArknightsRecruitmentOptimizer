"""ScreenTagReader: find the tag buttons in a frame and read each one."""

from __future__ import annotations

import logging
from typing import Any

from ..models import ScanResult, TagDetection
from .classify import OcrReader, TemplateBank, normalize_button
from .grid import find_tag_grid

log = logging.getLogger(__name__)


class ScreenTagReader:
    def __init__(self, bank: TemplateBank, ocr: OcrReader | None = None) -> None:
        self.bank = bank
        self.ocr = ocr

    def read(self, frame: Any) -> ScanResult:
        grid = find_tag_grid(frame)
        if grid is None:
            return ScanResult((), screen_found=False)
        detections: list[TagDetection] = []
        for cell in grid.buttons:
            x, y, w, h = cell.box
            crop = frame[max(y, 0) : y + h, max(x, 0) : x + w]
            image = normalize_button(crop)
            if image is None:
                continue
            reading = self.bank.classify(image)
            if reading.tag is None and self.ocr is not None:
                reading = self.ocr.classify(crop)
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
            detections.append(TagDetection(reading.tag, reading.confidence, cell.box))
        return ScanResult(tuple(detections), screen_found=True)
