"""Copy the smallest working set of Tesseract files into a folder, ready to bundle.

    python scripts/collect_tesseract.py DEST [SOURCE]

SOURCE is an installed Tesseract folder (default: the usual install locations or PATH). DEST
receives `libtesseract-5.dll`, the DLLs it needs, and `tessdata/eng.traineddata`: about 30 MB
instead of the full 69 MB install. Which DLLs are needed is found by following each DLL's import
table, so nothing is guessed and a changed Tesseract build is handled by the same command.

The result is checked by loading it: the engine is started from DEST alone and made to read a
line of text, so a missing DLL fails here, at build time, rather than on a player's PC.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT_DLL = "libtesseract-5.dll"


def dll_closure(source: Path, root: str = ROOT_DLL) -> dict[str, Path]:
    """`root` and every DLL in `source` it needs, directly or not (system DLLs are left out)."""
    import pefile

    available = {p.name.lower(): p for p in source.glob("*.dll")}
    found: dict[str, Path] = {}
    pending = [root.lower()]
    while pending:
        name = pending.pop()
        if name in found or name not in available:
            continue  # already handled, or a Windows system DLL that every PC has
        found[name] = available[name]
        pe = pefile.PE(str(available[name]), fast_load=True)
        pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        pending += [
            entry.dll.decode().lower() for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
        ]
        pe.close()
    if root.lower() not in found:
        raise FileNotFoundError(f"{root} not found in {source}")
    return found


def collect(dest: Path, source: Path | None = None) -> list[Path]:
    from arknights_recruit.vision import tesseract_api

    if source is None:
        located = tesseract_api.locate()
        if located is None:
            raise FileNotFoundError("Tesseract is not installed (or not found); pass SOURCE")
        source = located[0].parent
    data = source / "tessdata" / "eng.traineddata"
    if not data.exists():
        raise FileNotFoundError(f"{data} is missing")
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for path in dll_closure(source).values():
        shutil.copy2(path, dest / path.name)
        copied.append(dest / path.name)
    (dest / "tessdata").mkdir(exist_ok=True)
    shutil.copy2(data, dest / "tessdata" / data.name)
    copied.append(dest / "tessdata" / data.name)
    return copied


def verify(dest: Path) -> str:
    """Start the engine from `dest` only and read rendered text; returns what it read."""
    import cv2
    import numpy as np

    from arknights_recruit.vision.tesseract_api import TesseractEngine

    engine = TesseractEngine(dest / ROOT_DLL, dest / "tessdata")
    try:
        canvas = np.full((80, 320), 255, np.uint8)
        cv2.putText(canvas, "Defender", (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 0, 3)
        text = engine.read_line(canvas).strip()
    finally:
        engine.close()
    if "efender" not in text:
        raise RuntimeError(f"The collected Tesseract read {text!r}, not 'Defender'")
    return text


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    dest = Path(argv[0])
    source = Path(argv[1]) if len(argv) > 1 else None
    copied = collect(dest, source)
    size = sum(p.stat().st_size for p in copied) / 1e6
    print(f"Collected {len(copied)} files ({size:.1f} MB) into {dest}")
    print(f"Self-check read: {verify(dest)!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
