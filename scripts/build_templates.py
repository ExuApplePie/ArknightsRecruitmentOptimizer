"""Rebuild src/arknights_recruit/data/tag_templates.npz from the labelled screenshots.

    python scripts/build_templates.py

Reads tests/fixtures/manifest.json (screenshot -> tags in reading order) and keeps one
averaged template per tag and resolution. Add a screenshot and its labels to the manifest to
teach the reader a new tag or a new theme.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from arknights_recruit.vision.classify import TemplateBank, normalize_button
from arknights_recruit.vision.grid import find_tag_grid

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def main() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    bank: dict[str, list[np.ndarray]] = {}
    for name, info in manifest.items():
        if not info["tags"]:
            continue
        grid = find_tag_grid(cv2.imread(str(FIXTURES / name)))
        assert grid is not None, name
        for cell, tag in zip(grid.buttons, info["tags"], strict=True):
            x, y, w, h = cell.box
            image = normalize_button(cv2.imread(str(FIXTURES / name))[y : y + h, x : x + w])
            assert image is not None, (name, tag)
            bank.setdefault(tag, []).append(image)
    # Collapse near-duplicates: keep the first template of each distinct width bucket.
    kept: dict[str, list[np.ndarray]] = {}
    for tag, images in bank.items():
        for image in images:
            if all(abs(image.shape[1] - k.shape[1]) > 2 for k in kept.get(tag, [])):
                kept.setdefault(tag, []).append(image)
    TemplateBank(kept).save()
    print(f"saved templates for {len(kept)} tags ({sum(len(v) for v in kept.values())} images)")


if __name__ == "__main__":
    main()
