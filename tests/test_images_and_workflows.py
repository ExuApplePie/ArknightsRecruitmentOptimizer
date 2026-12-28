"""Image files on non-ASCII paths, and the data-refresh workflow's own guard."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

from arknights_recruit.vision.images import read_image, write_image

WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "data-refresh.yml"


def test_images_round_trip_through_a_non_ascii_path(tmp_path: Path) -> None:
    folder = tmp_path / "Ünïcode-ユーザー"
    folder.mkdir()
    picture = np.full((4, 6, 3), (1, 2, 3), np.uint8)
    write_image(folder / "shot.png", picture)
    assert [p.name for p in folder.iterdir()] == ["shot.png"]
    assert [p.name for p in tmp_path.iterdir()] == [folder.name]  # nothing under a garbled name
    assert np.array_equal(read_image(folder / "shot.png"), picture)


@pytest.mark.parametrize("content", [None, b"", b"not an image"])
def test_an_unreadable_image_is_none(tmp_path: Path, content: bytes | None) -> None:
    path = tmp_path / "x.png"
    if content is not None:
        path.write_bytes(content)
    assert read_image(path) is None


def test_refresh_workflow_writes_its_scratch_files_outside_the_repository() -> None:
    """The job fails if anything but the data file changed, so its own notes must not count."""
    text = WORKFLOW.read_text(encoding="utf-8")
    targets = re.findall(r"(?:\btee|(?<![0-9&=<-])>(?!>|&))\s+(\S+)", text)
    written = [t for t in targets if t.strip('"').endswith((".txt", ".md"))]
    assert len(written) == 2
    assert all(t.startswith('"$RUNNER_TEMP/') for t in written), written
