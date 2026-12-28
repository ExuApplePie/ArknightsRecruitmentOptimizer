"""Tesseract loaded into this process through its C API (no subprocess per image).

Why: the ``tesseract`` command line starts a new process for every image, and on a normal PC
that costs about 1.1 s even for a blank picture (measured, see docs/PERFORMANCE.md). Loading
``libtesseract`` once and calling it directly costs about 44 ms to start and about 4 ms per tag
button afterwards, which is what makes a scan finish well inside 0.1 s.

Only the handful of functions needed to read one line of text are bound.
"""

from __future__ import annotations

import atexit
import ctypes
import logging
import os
import shutil
import sys
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

PSM_SINGLE_LINE = 7
OEM_DEFAULT = 3
_DEFAULT_DIRS = (
    r"C:\Program Files\Tesseract-OCR",
    r"C:\Program Files (x86)\Tesseract-OCR",
)


def candidate_dirs(extra: Iterable[str | Path] = ()) -> list[Path]:
    """Folders that may hold libtesseract and tessdata, most specific first."""
    found: list[Path] = [Path(p) for p in extra if str(p)]
    if env := os.environ.get("TESSERACT_DIR"):
        found.append(Path(env))
    bundled = getattr(sys, "_MEIPASS", None)  # inside a PyInstaller executable
    if bundled:
        found.append(Path(bundled) / "tesseract")
    found.append(Path(sys.executable).parent / "tesseract")
    if on_path := shutil.which("tesseract"):
        found.append(Path(on_path).parent)
    found.extend(Path(p) for p in _DEFAULT_DIRS)
    return found


def locate(extra: Iterable[str | Path] = ()) -> tuple[Path, Path] | None:
    """(libtesseract DLL, tessdata folder) of the first folder that has both, else None."""
    for folder in candidate_dirs(extra):
        dlls = sorted(folder.glob("libtesseract*.dll")) if folder.is_dir() else []
        tessdata = folder / "tessdata"
        if dlls and (tessdata / "eng.traineddata").exists():
            return dlls[0], tessdata
    return None


class TesseractEngine:
    """One loaded Tesseract instance. Calls are serialised; a scan needs only ~20 ms in total."""

    def __init__(self, dll: Path, tessdata: Path, language: str = "eng") -> None:
        dll, tessdata = dll.resolve(), tessdata.resolve()  # add_dll_directory needs absolute paths
        if sys.platform == "win32":
            os.add_dll_directory(str(dll.parent))  # its dependencies sit beside it
        self._lib: Any = ctypes.CDLL(str(dll))
        lib = self._lib
        lib.TessBaseAPICreate.restype = ctypes.c_void_p
        lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.TessBaseAPISetImage.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
        lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
        lib.TessDeleteText.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIEnd.argtypes = [ctypes.c_void_p]
        lib.TessBaseAPIDelete.argtypes = [ctypes.c_void_p]
        self._lock = threading.Lock()
        self._handle: int | None = lib.TessBaseAPICreate()
        if self._init(tessdata, language) != 0:
            self.close()
            raise RuntimeError(f"Tesseract could not load {language!r} data from {tessdata}")
        lib.TessBaseAPISetPageSegMode(self._handle, PSM_SINGLE_LINE)
        atexit.register(self.close)

    def _init(self, tessdata: Path, language: str) -> int:
        """Load the language data; returns 0 on success.

        Tesseract cannot open a path with non-ASCII characters on Windows (the exe unpacks under
        the user's profile), so Python reads the file and hands over the bytes. Versions before
        5 have no call for that and are given the folder instead.
        """
        lib = self._lib
        if not hasattr(lib, "TessBaseAPIInit5"):
            return int(
                lib.TessBaseAPIInit3(self._handle, str(tessdata).encode(), language.encode())
            )
        try:
            data = (tessdata / f"{language}.traineddata").read_bytes()
        except OSError:
            return 1
        lib.TessBaseAPIInit5.argtypes = [
            ctypes.c_void_p,  # handle
            ctypes.c_char_p,  # data
            ctypes.c_int,  # data size
            ctypes.c_char_p,  # language
            ctypes.c_int,  # engine mode
            ctypes.c_void_p,  # configs
            ctypes.c_int,
            ctypes.c_void_p,  # variable names
            ctypes.c_void_p,  # variable values
            ctypes.c_size_t,
            ctypes.c_int,  # set only non-debug parameters
        ]
        return int(
            lib.TessBaseAPIInit5(
                self._handle,
                data,
                len(data),
                language.encode(),
                OEM_DEFAULT,
                None,
                0,
                None,
                None,
                0,
                0,
            )
        )

    def read_line(self, gray: Any) -> str:
        """Text of a single-line 8-bit grayscale image (dark text on white works best)."""
        height, width = gray.shape
        pixels = gray.tobytes()  # must stay alive until the text has been fetched
        with self._lock:
            if self._handle is None:
                raise RuntimeError("Tesseract engine is closed")
            self._lib.TessBaseAPISetImage(self._handle, pixels, width, height, 1, width)
            ptr = self._lib.TessBaseAPIGetUTF8Text(self._handle)
            try:
                return str(ctypes.string_at(ptr).decode("utf-8", "replace"))
            finally:
                self._lib.TessDeleteText(ptr)

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._lib.TessBaseAPIEnd(self._handle)
                self._lib.TessBaseAPIDelete(self._handle)
                self._handle = None


def open_engine(extra_dirs: Iterable[str | Path] = ()) -> TesseractEngine | None:
    """The in-process engine, or None when Tesseract is not installed or will not load."""
    found = locate(extra_dirs)
    if found is None:
        return None
    try:
        return TesseractEngine(*found)
    except Exception as exc:
        log.warning("Could not load Tesseract from %s: %s", found[0].parent, exc)
        return None
