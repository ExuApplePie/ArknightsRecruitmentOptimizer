"""Finding and reading the recruitment tags in a screenshot of the game."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..app import TagReader
    from ..config import Config
    from ..models import RecruitPool


def build_reader(pool: RecruitPool, cfg: Config) -> TagReader:
    """Create the tag reader for the live app. Filled in with the detection work."""
    raise NotImplementedError("Tag detection has not been implemented yet.")
