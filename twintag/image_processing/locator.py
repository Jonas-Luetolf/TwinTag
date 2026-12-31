"""
Finds the files of database entries below a root folder (the folder the
database lives in) - used by gui.inspector_tab.InspectorTab.

Stored paths can't be trusted as they are: the GUI writes absolute
paths, older databases contain relative ones, and folders get moved.
So the root is indexed once and files are matched by filename, with the
stored path only used to tell apart several files of the same name.

Names are compared in Unicode NFC: macOS volumes may return "ü" as two
code points (NFD) where the database has one, or the other way round.

Qt-free and read-only, safe to run on a worker thread.
"""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePath, PurePosixPath
from typing import Callable, Dict, List, Optional, Set, Tuple

from twintag.database.models import Photo
from twintag.image_processing.scanner import is_export_folder, is_metadata_file

EXPORT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
SIDECAR_EXTENSIONS = {".xmp", ".rrdata"}  # darktable, RapidRAW, ...
# "<original>_edited" or "<original>_edited_<anything>"
_EDITED_SUFFIX = re.compile(r"_edited(_.*)?$", re.IGNORECASE)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _parts(path: PurePath) -> Tuple[str, ...]:
    """Path parts as used for comparisons."""
    return tuple(map(_nfc, path.parts))


@dataclass
class LocatedPhoto:
    """A database entry together with the files found for it."""

    photo: Photo
    tags: Dict[str, str]
    jpg_path: Optional[Path] = None
    raw_path: Optional[Path] = None
    missing: List[str] = field(default_factory=list)  # names of files not found
    moved: bool = False  # found, but not where the database says
    # "jpg_path"/"raw_path" where the file found may be just a copy
    ambiguous: Set[str] = field(default_factory=set)
    sidecars: List[Path] = field(default_factory=list)  # editing files
    # As in the database, oldest first
    exports: List[Path] = field(default_factory=list)

    @property
    def path(self) -> Optional[Path]:
        """File used for preview and opening: JPG if found, else RAW."""
        return self.jpg_path or self.raw_path

    @property
    def shown_path(self) -> Optional[Path]:
        """What is previewed and opened: the newest export, if any."""
        return self.exports[-1] if self.exports else self.path


@dataclass
class FolderIndex:
    """Every directory and file below a root folder."""

    root: Path
    folders: List[Path] = field(default_factory=list)
    files: Dict[str, List[Path]] = field(default_factory=dict)  # by NFC filename
    # Images in export folders; never taken for originals.
    exports: List[Path] = field(default_factory=list)
    has_export_folder: bool = False
    sidecars: Dict[Path, List[Path]] = field(default_factory=dict)  # by folder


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
        index.folders.extend(
            directory / name for name in dirnames if not is_export_folder(name)
        )
        exporting = any(map(is_export_folder, directory.relative_to(root).parts))
        index.has_export_folder |= exporting
        for name in filenames:
            if is_metadata_file(name):
                continue
            path = directory / name
            suffix = path.suffix.lower()
            if exporting:
                if suffix in EXPORT_EXTENSIONS:
                    index.exports.append(path)
                continue
            if suffix in SIDECAR_EXTENSIONS:
                index.sidecars.setdefault(directory, []).append(path)
            index.files.setdefault(_nfc(name), []).append(path)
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


def _find_file(
    stored: str, index: FolderIndex
) -> Tuple[Optional[Path], bool, bool]:
    """Returns (file or None, moved, ambiguous) for one stored path."""
    # Databases may come from Windows.
    wanted = PurePosixPath(stored.replace("\\", "/"))
    candidates = index.files.get(_nfc(wanted.name), [])
    # Exactly where the database says (relative paths start at the root).
    exact = index.root / wanted
    if exact in candidates:
        return exact, False, False
    for candidate in candidates:
        if _parts(candidate) == _parts(exact):
            return candidate, False, False
    original = Path(stored)
    outside = (
        original.is_absolute()
        and not Path(_nfc(stored)).is_relative_to(_nfc(str(index.root)))
        and original.is_file()
    )
    if candidates:
        scores = [_common_tail(_parts(c), _parts(wanted)) for c in candidates]
        best = candidates[scores.index(max(scores))]
        # Names are unique per photo (date + ID), so several files of one
        # name are copies/backups. The closest one is shown, but repair
        # must not guess; neither while the recorded file still exists.
        ambiguous = outside or len(candidates) > 1
        if wanted.is_absolute():
            moved = _parts(best) != _parts(wanted)
        else:
            # A relative path may start above or below the root
            # (depending on where it was written from).
            relative = _parts(best.relative_to(index.root))
            shorter = min(len(relative), len(wanted.parts))
            moved = _common_tail(relative, _parts(wanted)) < shorter
        return best, moved or len(candidates) > 1, ambiguous

    # Not below the root - it may still be at its absolute location.
    if original.is_absolute() and original.is_file():
        return original, False, False
    return None, False, False


def find_sidecars(image: Path, index: FolderIndex) -> List[Path]:
    """
    Editing files next to `image`: "IMG.CR2.xmp", "IMG.CR2.<id>.rrdata"
    or "IMG.xmp".
    """
    pattern = re.compile(
        rf"(?:{re.escape(_nfc(image.name))}(?:\.[^.]+)?|{re.escape(_nfc(image.stem))})"
        r"\.[^.]+"
    )
    return [
        p
        for p in index.sidecars.get(image.parent, [])
        if pattern.fullmatch(_nfc(p.name))
    ]


def match_exports(
    exports: List[Path], photos: List[Photo]
) -> Tuple[List[Tuple[int, Path]], List[Path]]:
    """
    Assigns exports to photos by filename. Returns ((photo ID, export)
    pairs, exports without a photo).
    """
    by_name = {_nfc(p.new_filename).casefold(): p.id for p in photos}
    matched, unmatched = [], []
    for path in exports:
        stem = _nfc(path.stem).casefold()
        photo_id = by_name.get(stem, by_name.get(_EDITED_SUFFIX.sub("", stem)))
        if photo_id is None:
            unmatched.append(path)
        else:
            matched.append((photo_id, path))
    return matched, unmatched


def locate_photo(
    photo: Photo,
    tags: Dict[str, str],
    index: FolderIndex,
    exports: List[str] = (),
) -> LocatedPhoto:
    """Looks up the JPG and/or RAW of one database entry."""
    located = LocatedPhoto(photo, tags)
    for attribute, stored in (
        ("jpg_path", photo.current_jpg_path),
        ("raw_path", photo.current_raw_path),
    ):
        if not stored:
            continue
        found, moved, ambiguous = _find_file(stored, index)
        if found is None:
            located.missing.append(PurePosixPath(stored.replace("\\", "/")).name)
        else:
            setattr(located, attribute, found)
            located.moved = located.moved or moved
            if ambiguous:
                located.ambiguous.add(attribute)
    for image in (located.jpg_path, located.raw_path):
        if image is not None:
            located.sidecars += [
                p for p in find_sidecars(image, index) if p not in located.sidecars
            ]
    located.exports = sorted(
        (path for path in (index.root / s for s in exports) if path.is_file()),
        key=lambda path: (path.stat().st_mtime, path.name),
    )
    return located


def find_repairs(
    entries: List[LocatedPhoto], to_stored: Callable[[str], str]
) -> Dict[int, Tuple[Optional[str], Optional[str]]]:
    """
    Entries whose stored paths differ from what they should be: photo
    ID -> (current_jpg_path, current_raw_path). Missing and ambiguous
    files keep their stored value. `to_stored` turns a found file into
    the value to store (database.Database.stored_path).
    """
    repairs = {}
    for entry in entries:
        old = (entry.photo.current_jpg_path, entry.photo.current_raw_path)
        new = list(old)
        for i, attribute in enumerate(("jpg_path", "raw_path")):
            found = getattr(entry, attribute)
            if old[i] and found is not None and attribute not in entry.ambiguous:
                value = to_stored(str(found))
                # A different Unicode form alone is no reason to rewrite.
                if _nfc(value) != _nfc(old[i]):
                    new[i] = value
        if tuple(new) != old:
            repairs[entry.photo.id] = tuple(new)
    return repairs
