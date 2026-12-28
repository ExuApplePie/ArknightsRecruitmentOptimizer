"""Read and write image files on any path.

OpenCV's own ``imread``/``imwrite`` mangle non-ASCII paths on Windows (a user name is enough):
reading fails, and writing reports success while the file lands under a garbled name.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np


def read_image(path: Path) -> Any | None:
    """The BGR image in `path`, or None if it cannot be read as one."""
    try:
        data = np.frombuffer(path.read_bytes(), np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def write_image(path: Path, image: Any) -> None:
    """Save `image` in the format given by the suffix of `path`; raises OSError on failure."""
    ok, data = cv2.imencode(path.suffix, image)
    if not ok:
        raise OSError(f"Could not encode an image for {path}")
    path.write_bytes(data.tobytes())
