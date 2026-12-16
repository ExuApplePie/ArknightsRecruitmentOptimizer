"""Measure hotkey-press-to-result latency stage by stage.

    python scripts/benchmark_scan.py [runs]

Uses the bundled screenshots for reading and the real screen for capture, so it needs no game.
Stages: capture (mss), find the tag grid, read the 5 buttons (OCR + templates), solve and build
rows, and draw the overlay card (Tk). Prints median / 95th percentile / worst for each and for
the total. The target is a total under 100 ms.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
import tkinter as tk
from pathlib import Path

import cv2
import mss
import numpy as np

from arknights_recruit.config import Config
from arknights_recruit.overlay.tk_overlay import BACKGROUND, build_row_widgets
from arknights_recruit.pool import load_pool
from arknights_recruit.rows import build_rows, seen_row
from arknights_recruit.solver import highlights
from arknights_recruit.vision import build_reader
from arknights_recruit.vision.grid import find_tag_grid

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def ms_since(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def summary(name: str, xs: list[float]) -> None:
    xs = sorted(xs)
    p95 = xs[min(int(len(xs) * 0.95), len(xs) - 1)]
    print(
        f"{name:<26} median {statistics.median(xs):6.1f}   p95 {p95:6.1f}   max {xs[-1]:6.1f}  ms"
    )


def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    cfg, pool = Config(), load_pool()
    t0 = time.perf_counter()
    reader = build_reader(pool, cfg)
    print(f"start-up (once, includes OCR engine load + warm-up): {ms_since(t0):.0f} ms")
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    frames = [
        cv2.imread(str(FIXTURES / n)) for n, i in manifest.items() if i["tags"] and "1440p" in n
    ]
    root = tk.Tk()
    root.configure(bg=BACKGROUND)
    stages: dict[str, list[float]] = {k: [] for k in ("capture", "grid", "read", "solve", "draw")}
    totals: list[float] = []
    capture_failed = False
    with mss.MSS() as screen:
        mon = screen.monitors[1]  # primary monitor, whatever its size
        region = {k: mon[k] for k in ("left", "top", "width", "height")}
        print(f"capturing the primary monitor, {mon['width']}x{mon['height']} px")
        for i in range(runs):
            frame = frames[i % len(frames)]
            t = time.perf_counter()
            try:
                np.ascontiguousarray(np.asarray(screen.grab(region))[:, :, :3])
                stages["capture"].append(ms_since(t))
            except mss.exception.ScreenShotError:  # locked screen, no desktop session, ...
                capture_failed = True
            t = time.perf_counter()
            find_tag_grid(frame)
            stages["grid"].append(ms_since(t))
            t = time.perf_counter()
            result = reader.read(frame)  # includes its own grid search
            stages["read"].append(ms_since(t))
            t = time.perf_counter()
            found = highlights(pool, result.tags, minutes=cfg.solver.minutes)
            rows = [*build_rows(found, cfg.overlay.max_rows), seen_row(result.detections, 0.6)]
            stages["solve"].append(ms_since(t))
            t = time.perf_counter()
            for child in root.winfo_children():
                child.destroy()
            build_row_widgets(root, rows, cfg.overlay.font_size)
            root.update_idletasks()
            root.update()
            stages["draw"].append(ms_since(t))
            totals.append(
                (stages["capture"][-1] if stages["capture"] else 0.0)
                + stages["read"][-1]
                + stages["solve"][-1]
                + stages["draw"][-1]
            )
    for name, xs in stages.items():
        if xs:
            summary(name + (" (inside read)" if name == "grid" else ""), xs)
        else:
            print(f"{name:<26} unavailable (screen capture failed; is the screen locked?)")
    summary("TOTAL press-to-drawn" + (" (no capture)" if capture_failed else ""), totals)
    over = sum(1 for x in totals if x > 100)
    print(f"{over}/{runs} runs over 100 ms")
    root.destroy()


if __name__ == "__main__":
    main()
