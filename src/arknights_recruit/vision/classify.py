"""Turn a cropped tag button into a tag name.

Two readers, in order of preference:

1. **Template matching** against glyph images learned from real game screenshots. It needs no
   extra software, runs in about a millisecond, and is immune to OCR misreads, but it only knows
   the tags we have a screenshot of.
2. **Tesseract**, constrained to the pool's tag vocabulary, for any tag without a template. It is
   optional: if it is not installed, unknown tags are reported as unreadable rather than guessed.

Both return a confidence in 0..1 that is the *margin over the runner-up*, so an ambiguous read
scores low instead of confidently wrong.
"""

from __future__ import annotations

import difflib
import logging
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

log = logging.getLogger(__name__)

CANVAS_HEIGHT = 40
TEMPLATE_FILE = Path(__file__).resolve().parent.parent / "data" / "tag_templates.npz"
DASHES = str.maketrans({"-": "–", "—": "–", "‑": "–"})  # the game draws hyphens as en dashes


def canonical(tag: str) -> str:
    return tag.translate(DASHES)


def normalize_button(crop: Any) -> Any | None:
    """Reduce a button crop (BGR or gray) to a size- and theme-independent text image.

    The crop is cut to the text, scaled to a fixed height, stripped of specks of dust (the game
    draws drifting particles over the panel) and scaled to 0..1, so the same tag gives the same
    image at any resolution. Returns None when no text is found.
    """
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    h, w = gray.shape
    inner = gray[int(0.10 * h) : int(0.90 * h), int(0.03 * w) : int(0.97 * w)]
    if inner.size == 0:
        return None
    width = max(int(inner.shape[1] * CANVAS_HEIGHT / inner.shape[0]), 1)
    inner = cv2.resize(inner, (width, CANVAS_HEIGHT), interpolation=cv2.INTER_AREA).astype(
        np.float32
    )
    background = float(np.median(inner))
    top = float(np.percentile(inner, 99.5))
    if top - background < 40:
        return None  # no contrast: nothing written here
    scaled = np.clip((inner - background) / (top - background), 0, 1)
    binary = (scaled > 0.5).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    keep = np.zeros_like(binary)
    for i in range(1, count):
        if stats[i, cv2.CC_STAT_AREA] >= 10:
            keep[labels == i] = 1
    columns = np.where(keep.any(axis=0))[0]
    if len(columns) == 0:
        return None
    masked = scaled * cv2.dilate(keep, np.ones((5, 5), np.uint8))
    return masked[:, columns.min() : columns.max() + 1]


def similarity(a: Any, b: Any, max_width_skew: float = 0.15) -> float:
    """Normalised correlation of two text images, or -1 when their widths differ too much."""
    wa, wb = a.shape[1], b.shape[1]
    if abs(wa - wb) / max(wa, wb) > max_width_skew:
        return -1.0
    width = (wa + wb) // 2
    x = cv2.GaussianBlur(cv2.resize(a, (width, CANVAS_HEIGHT)), (0, 0), 1.0)
    y = cv2.GaussianBlur(cv2.resize(b, (width, CANVAS_HEIGHT)), (0, 0), 1.0)
    x = x - x.mean()
    y = y - y.mean()
    return float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-9))


@dataclass(frozen=True, slots=True)
class Reading:
    tag: str | None
    confidence: float
    method: str


class TemplateBank:
    """Reference images per tag. Several per tag are kept, one for each theme or scale seen."""

    def __init__(self, templates: Mapping[str, list[Any]]) -> None:
        self.templates = {canonical(k): v for k, v in templates.items()}

    @property
    def tags(self) -> set[str]:
        return set(self.templates)

    def restricted_to(self, vocabulary: Iterable[str]) -> TemplateBank:
        """A bank holding only the templates of tags in `vocabulary` (dash spelling ignored)."""
        allowed = {canonical(t) for t in vocabulary}
        return TemplateBank({k: v for k, v in self.templates.items() if k in allowed})

    def classify(self, image: Any, min_similarity: float = 0.80) -> Reading:
        best: dict[str, float] = {}
        for tag, variants in self.templates.items():
            best[tag] = max((similarity(image, t) for t in variants), default=-1.0)
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        if not ranked or ranked[0][1] < min_similarity:
            return Reading(None, 0.0, "template")
        top = ranked[0][1]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = top - runner_up
        # Margin, scaled so a 0.15 lead counts as fully certain.
        confidence = margin / 0.15
        # Look-alike pairs (Medic/Melee, Sniper/Starter) keep a small margin even on a
        # near-exact match, so a very strong absolute match with a clear lead is trusted too.
        if margin >= 0.03:
            confidence = max(confidence, (top - 0.90) / 0.08)
        return Reading(ranked[0][0], float(np.clip(confidence, 0, 1)), "template")

    def save(self, path: Path = TEMPLATE_FILE) -> None:
        arrays: dict[str, Any] = {}
        for tag, variants in self.templates.items():
            for i, t in enumerate(variants):
                arrays[f"{tag}|{i}"] = t.astype(np.float16)
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: Path = TEMPLATE_FILE) -> TemplateBank:
        if not path.exists():
            return cls({})
        out: dict[str, list[Any]] = {}
        with np.load(path) as data:
            for key in data.files:
                out.setdefault(key.rsplit("|", 1)[0], []).append(data[key].astype(np.float32))
        return cls(out)


TESSERACT_LOCATIONS = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
)


class OcrReader:
    """Tesseract, snapped to the fixed tag vocabulary. Absent tesseract means no OCR.

    Prefers the in-process engine (about 4 ms per button); falls back to the ``pytesseract``
    command-line wrapper (about 1 s per button, one process each) if only that is installed.
    """

    def __init__(self, vocabulary: Iterable[str], tesseract_dir: str = "") -> None:
        from .tesseract_api import open_engine

        self.vocabulary = [canonical(t) for t in vocabulary]
        self.available = False
        self.backend = "none"
        self._engine = open_engine([tesseract_dir])
        self._tess: Any = None
        if self._engine is not None:
            self.available, self.backend = True, "in-process"
            log.info("Tesseract OCR loaded in-process")
            return
        try:
            import pytesseract

            self._connect(pytesseract)
            self._tess = pytesseract
            self.available, self.backend = True, "subprocess"
            log.warning("Tesseract runs as a separate process per tag (slow, about 1 s each)")
        except Exception as exc:  # missing module or missing binary
            log.warning(
                "Tesseract OCR unavailable (%s). Only tags with a template image can be read, "
                "and unknown tags will show as '?'. Install Tesseract (and see the "
                "tesseract_dir setting) to fix.",
                exc,
            )

    @property
    def parallel(self) -> bool:
        """Whether reading several buttons at once helps (it does only for subprocesses)."""
        return self.backend == "subprocess"

    def warm_up(self) -> None:
        """Run once on a blank image so the first real scan does not pay start-up costs."""
        if self.available:
            # Real text, not a blank page: Tesseract prints diagnostics for an empty image.
            canvas = np.full((60, 200), 255, np.uint8)
            cv2.putText(canvas, "Tag", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 0, 3)
            self._text(canvas)

    def _text(self, padded: Any) -> str:
        if self._engine is not None:
            return self._engine.read_line(padded)
        return str(self._tess.image_to_string(padded, config="--psm 7"))

    @staticmethod
    def _connect(pytesseract: Any) -> None:
        """Find the tesseract binary, also when it is installed but not on PATH."""
        try:
            pytesseract.get_tesseract_version()
            return
        except Exception:
            for location in TESSERACT_LOCATIONS:
                if Path(location).exists():
                    pytesseract.pytesseract.tesseract_cmd = location
                    pytesseract.get_tesseract_version()
                    return
            raise

    def classify(self, crop: Any) -> Reading:
        if not self.available:
            return Reading(None, 0.0, "ocr-unavailable")
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        h, w = gray.shape
        inner = cv2.resize(
            gray[int(0.12 * h) : int(0.88 * h), int(0.04 * w) : int(0.96 * w)],
            None,
            fx=3,
            fy=3,
            interpolation=cv2.INTER_CUBIC,
        )
        # Light text on a dark button -> dark text on white, which Tesseract prefers.
        inverted = 255 - cv2.normalize(inner, np.empty_like(inner), 0, 255, cv2.NORM_MINMAX)
        padded = cv2.copyMakeBorder(inverted, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        return self.snap(self._text(padded))

    def snap(self, raw: str) -> Reading:
        """Nearest vocabulary tag to the OCR text; the confidence is the lead over the next."""
        text = re.sub(r"^[^A-Za-z]+|[^A-Za-z]+$", "", canonical(raw.strip()))  # dust, stray marks
        if not text:
            return Reading(None, 0.0, "ocr")
        scored = sorted(
            (
                (difflib.SequenceMatcher(None, text.casefold(), v.casefold()).ratio(), v)
                for v in self.vocabulary
            ),
            reverse=True,
        )
        if not scored or scored[0][0] < 0.75:
            return Reading(None, 0.0, "ocr")
        best, tag = scored[0]
        runner_up = scored[1][0] if len(scored) > 1 else 0.0
        if best == 1.0:  # the text is exactly a known tag
            return Reading(tag, 1.0, "ocr")
        return Reading(tag, float(np.clip((best - runner_up) / 0.3, 0, 1)) * 0.9, "ocr")
