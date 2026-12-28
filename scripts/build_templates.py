"""Rebuild src/arknights_recruit/data/tag_templates.npz from the labelled screenshots.

    python scripts/build_templates.py

Reads tests/fixtures/manifest.json (screenshot -> tags in reading order) and keeps, per tag,
the first picture of each distinct text width. Add a screenshot and its labels to the manifest to
teach the reader a new tag or a new theme.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from arknights_recruit.vision.classify import TemplateBank, normalize_button
from arknights_recruit.vision.grid import find_tag_grid
from arknights_recruit.vision.images import read_image

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--samples",
        type=Path,
        help="also learn from button pictures saved by collect_tag_samples (<folder>/<Tag>/*.png)",
    )
    args = parser.parse_args()
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    bank: dict[str, list[np.ndarray]] = {}
    for name, info in manifest.items():
        if not info["tags"]:
            continue
        frame = cv2.imread(str(FIXTURES / name))
        grid = find_tag_grid(frame)
        assert grid is not None, name
        for cell, tag in zip(grid.buttons, info["tags"], strict=True):
            x, y, w, h = cell.box
            image = normalize_button(frame[y : y + h, x : x + w])
            assert image is not None, (name, tag)
            bank.setdefault(tag, []).append(image)
    if args.samples is not None:
        for folder in sorted(p for p in args.samples.iterdir() if p.is_dir()):
            for picture in sorted(folder.glob("*.png")):
                image = normalize_button(read_image(picture))
                if image is None:
                    print(f"skipped {picture}: no readable text")
                    continue
                bank.setdefault(folder.name, []).append(image)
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
