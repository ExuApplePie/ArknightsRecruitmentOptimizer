"""Bundling Tesseract into the executable (scripts/collect_tesseract.py) and `doctor`."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from arknights_recruit.vision import tesseract_api

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "collect_tesseract.py"


def collector() -> ModuleType:
    spec = importlib.util.spec_from_file_location("collect_tesseract", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def installed_tesseract() -> Path:
    pytest.importorskip("pefile")
    found = tesseract_api.locate()
    if found is None:
        pytest.skip("Tesseract is not installed")
    return found[0].parent


def test_closure_is_the_root_dll_plus_only_what_it_needs() -> None:
    source = installed_tesseract()
    closure = collector().dll_closure(source)
    assert "libtesseract-5.dll" in closure
    assert "libleptonica-6.dll" in closure  # a direct dependency
    everything = {p.name.lower() for p in source.glob("*.dll")}
    # The install also ships GUI/graphics libraries the library does not use; they stay out.
    assert len(closure) < len(everything)
    assert "libcairo-2.dll" not in closure


def test_collected_files_alone_can_read_text(tmp_path: Path) -> None:
    """The bundle must work from its own folder, so a missing DLL fails the build, not a player."""
    source = installed_tesseract()
    module = collector()
    copied = module.collect(tmp_path / "bundle", source)
    names = {p.name for p in copied}
    assert "libtesseract-5.dll" in names and "eng.traineddata" in names
    assert "efender" in module.verify(tmp_path / "bundle")


def test_bundle_reads_text_from_a_non_ascii_folder(tmp_path: Path) -> None:
    """The exe unpacks under the user's profile, whose name may not be ASCII."""
    source = installed_tesseract()
    module = collector()
    module.collect(tmp_path / "Ünïcode-ユーザー" / "tesseract", source)
    assert "efender" in module.verify(tmp_path / "Ünïcode-ユーザー" / "tesseract")


def test_bundle_is_much_smaller_than_the_full_install(tmp_path: Path) -> None:
    source = installed_tesseract()
    copied = collector().collect(tmp_path / "bundle", source)
    full = sum(p.stat().st_size for p in source.rglob("*") if p.is_file())
    assert sum(p.stat().st_size for p in copied) < full / 2


def test_collect_fails_loudly_when_language_data_is_missing(tmp_path: Path) -> None:
    source = installed_tesseract()
    broken = tmp_path / "broken"
    broken.mkdir()
    for dll in source.glob("*.dll"):
        (broken / dll.name).write_bytes(dll.read_bytes()[:0])  # names only; no tessdata
    with pytest.raises(FileNotFoundError):
        collector().collect(tmp_path / "out", broken)


def test_engine_prefers_the_bundled_folder_inside_an_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a PyInstaller exe, sys._MEIPASS/tesseract is searched before any installed copy."""
    monkeypatch.setattr("sys._MEIPASS", str(tmp_path), raising=False)
    assert tesseract_api.candidate_dirs()[0] == tmp_path / "tesseract"


def test_doctor_passes_with_the_fast_engine(capsys: pytest.CaptureFixture[str]) -> None:
    from arknights_recruit.cli import EXIT_OK, main

    if tesseract_api.locate() is None:
        pytest.skip("Tesseract is not installed")
    assert main(["doctor"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "in-process" in out and "OK:" in out


def test_doctor_exits_nonzero_when_ocr_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CI relies on this: an exe built without Tesseract must fail the smoke test."""
    from arknights_recruit.cli import EXIT_ERROR, main
    from arknights_recruit.vision import classify

    class NoOcr:
        backend = "none"
        available = False

        def __init__(self, *args: object, **kwargs: object) -> None: ...

    monkeypatch.setattr(classify, "OcrReader", NoOcr)
    assert main(["doctor"]) == EXIT_ERROR
    assert "PROBLEM" in capsys.readouterr().out


def test_engine_accepts_relative_paths(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """CI collects Tesseract into the relative folder build/tesseract; Windows refuses a relative
    DLL directory, so the engine must make its paths absolute itself."""
    import pytest

    from arknights_recruit.vision.tesseract_api import TesseractEngine, locate

    found = locate(())
    if found is None or not hasattr(__import__("os"), "add_dll_directory"):
        pytest.skip("needs a Windows Tesseract installation")
    dll, tessdata = found
    import shutil

    shutil.copytree(dll.parent, tmp_path / "t")
    monkeypatch.chdir(tmp_path)
    from pathlib import Path

    engine = TesseractEngine(Path("t") / dll.name, Path("t") / "tessdata")
    engine.close()
