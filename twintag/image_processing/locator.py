"""
Finds the files of database entries below a root folder (the folder the
database lives in) - used by gui.inspector_tab.InspectorTab.

Stored paths can't be trusted as they are: the GUI writes absolute
paths, older databases contain relative ones, and folders get moved.
So the root is indexed once and files are matched by filename, with the
stored path only used to tell apart several files of the same name.

Qt-free and read-only, safe to run on a worker thread.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Optional, Tuple

from twintag.database.models import Photo


@dataclass
class LocatedPhoto:
    """A database entry together with the files found for it."""

    photo: Photo
    tags: Dict[str, str]
    jpg_path: Optional[Path] = None
    raw_path: Optional[Path] = None
    missing: List[str] = field(default_factory=list)  # names of files not found
    moved: bool = False  # found, but not where the database says

    @property
    def path(self) -> Optional[Path]:
        """File used for preview and opening: JPG if found, else RAW."""
        return self.jpg_path or self.raw_path


@dataclass
class FolderIndex:
    """Every directory and file below a root folder."""

    root: Path
    folders: List[Path] = field(default_factory=list)
    files: Dict[str, List[Path]] = field(default_factory=dict)  # by filename


def index_folder(
    root: Path,
    on_progress: Optional[Callable[[int], None]] = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> FolderIndex:
    """Walks `root` recursively, skipping hidden directories."""
    index = FolderIndex(root)
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if cancelled():
            break
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        directory = Path(dirpath)
        index.folders.extend(directory / name for name in dirnames)
        for name in filenames:
            index.files.setdefault(name, []).append(directory / name)
        count += len(filenames)
        if on_progress is not None:
            on_progress(count)
    return index


def _common_tail(a: Tuple[str, ...], b: Tuple[str, ...]) -> int:
    length = 0
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            break
        length += 1
    return length


def _find_file(stored: str, index: FolderIndex) -> Tuple[Optional[Path], bool]:
    """Returns (file or None, moved) for one stored path."""
    # Databases may come from Windows.
    wanted = PurePosixPath(stored.replace("\\", "/"))
    candidates = index.files.get(wanted.name, [])
    if candidates:
        best = max(candidates, key=lambda c: _common_tail(c.parts, wanted.parts))
        if wanted.is_absolute():
            moved = best.parts != wanted.parts
        else:
            # A relative path may start above or below the root
            # (depending on where it was written from).
            relative = best.relative_to(index.root).parts
            shorter = min(len(relative), len(wanted.parts))
            moved = _common_tail(relative, wanted.parts) < shorter
        return best, moved

    # Not below the root - it may still be at its absolute location.
    original = Path(stored)
    if original.is_absolute() and original.is_file():
        return original, False
    return None, False


def locate_photo(
    photo: Photo, tags: Dict[str, str], index: FolderIndex
) -> LocatedPhoto:
    """Looks up the JPG and/or RAW of one database entry."""
    located = LocatedPhoto(photo, tags)
    for attribute, stored in (
        ("jpg_path", photo.current_jpg_path),
        ("raw_path", photo.current_raw_path),
    ):
        if not stored:
            continue
        found, moved = _find_file(stored, index)
        if found is None:
            located.missing.append(PurePosixPath(stored.replace("\\", "/")).name)
        else:
            setattr(located, attribute, found)
            located.moved = located.moved or moved
    return located
