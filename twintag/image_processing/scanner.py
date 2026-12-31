"""
Scans an import folder for JPG/RAW files and groups them into
ImagePair objects by matching filename (without extension). Supports
JPG+RAW pairs, lone JPGs, and lone RAWs - an ImagePair always has at
least one of the two paths set, never both empty.

Matching is based ONLY on the filename (same directory) - no check
against EXIF time, file size, etc.

Also detects files whose name already matches the target
`YYYYMMDD_ID(...)` format (likely from a previous run). These are
flagged separately so the user can decide, before editing, whether to
re-tag or leave them untouched (see gui.dialogs.AlreadyFormattedDialog).

Capture time is deliberately NOT read here - that would mean one
exiftool process per image, noticeably slow for a folder with a few
hundred images before the user can even start tagging. It's loaded
lazily instead (see models.image_pair.ImagePair.ensure_capture_datetime,
called when an image is shown, or at the latest during final ID
assignment in renamer.assign_ids_and_new_names - ID and filename are
only decided at the end anyway). So sorting here is just alphabetical.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from twintag.models.image_pair import ImagePair

JPG_EXTENSIONS = {".jpg", ".jpeg"}
RAW_EXTENSIONS = {".cr2", ".cr3", ".arw"}
SUPPORTED_EXTENSIONS = JPG_EXTENSIONS | RAW_EXTENSIONS
# Folder the edited images are exported to (to become a setting).
EXPORT_FOLDER = "dieguten"

# Matches the target filename format: YYYYMMDD_ID, optionally followed
# by more "_"-separated tag values. ID can have any number of digits
# (dynamic width, see renamer.py).
_EXISTING_FORMAT_RE = re.compile(r"^(\d{8})_(\d+)(?:_.*)?$")


def detect_existing_format(stem: str):
    """
    Checks whether `stem` already matches the target YYYYMMDD_ID(...)
    format.

    Returns (date, id) on success, else None. Invalid dates (e.g.
    "20261399") count as no match.
    """
    match = _EXISTING_FORMAT_RE.match(stem)
    if not match:
        return None
    date_str, id_str = match.group(1), match.group(2)
    try:
        parsed_date = datetime.strptime(date_str, "%Y%m%d").date()
    except ValueError:
        return None
    return parsed_date, int(id_str)


@dataclass
class ScanResult:
    """Result of a folder scan, as shown in the overview dialog."""

    pairs: List[ImagePair] = field(default_factory=list)
    jpg_count: int = 0
    raw_count: int = 0
    unsupported_count: int = 0
    unsupported_files: List[Path] = field(default_factory=list)

    @property
    def pair_count(self) -> int:
        return len(self.pairs)

    @property
    def raw_only_count(self) -> int:
        """
        Number of pairs without a JPG (RAW only). Their preview comes
        from the camera JPEG embedded in the RAW file (see
        gui.image_viewer.ImageViewer._load_full_pixmap) - not "no
        preview", just a different source for it.
        """
        return sum(1 for p in self.pairs if p.jpg_path is None)

    @property
    def already_formatted_pairs(self) -> List[ImagePair]:
        """Subset of `pairs` whose filename already matches the target format."""
        return [p for p in self.pairs if p.already_formatted]


def is_export_folder(name: str) -> bool:
    return name.casefold() == EXPORT_FOLDER


def is_metadata_file(name: str) -> bool:
    """
    "._<name>" files macOS puts next to each file on network and exFAT
    drives. They carry the image's extension but are no images.
    """
    return name.startswith("._")


def _iter_files(folder: Path, recursive: bool):
    if recursive:
        # Exports are not originals; only the chosen folder itself may
        # be an export folder.
        yield from (
            p
            for p in folder.rglob("*")
            if p.is_file()
            and not any(map(is_export_folder, p.relative_to(folder).parts[:-1]))
        )
    else:
        yield from (p for p in folder.iterdir() if p.is_file())


def scan_folder(folder: Path, recursive: bool = False) -> ScanResult:
    """Scans `folder` (optionally with subfolders) and builds ImagePair objects."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NotADirectoryError(f"Ordner nicht gefunden: {folder}")

    # Group by (directory, filename without extension)
    groups: Dict[Tuple[Path, str], Dict[str, Path]] = {}
    unsupported: List[Path] = []
    jpg_count = 0
    raw_count = 0

    for path in _iter_files(folder, recursive):
        if is_metadata_file(path.name):
            continue
        suffix = path.suffix.lower()
        key = (path.parent, path.stem)

        if suffix in JPG_EXTENSIONS:
            groups.setdefault(key, {})["jpg"] = path
            jpg_count += 1
        elif suffix in RAW_EXTENSIONS:
            groups.setdefault(key, {})["raw"] = path
            raw_count += 1
        else:
            unsupported.append(path)

    pairs: List[ImagePair] = []
    for (parent, stem), files in groups.items():
        jpg_path = files.get("jpg")
        raw_path = files.get("raw")

        # Capture time is NOT read here, see module docstring -
        # pair.capture_datetime stays None until loaded lazily.
        pair = ImagePair(
            stem=stem,
            jpg_path=jpg_path,
            raw_path=raw_path,
        )

        existing = detect_existing_format(stem)
        if existing is not None:
            pair.already_formatted = True
            pair.existing_date, pair.existing_id = existing

        pairs.append(pair)

    # Without a known capture time, filename is the only sensible
    # default ordering.
    pairs.sort(key=lambda p: p.stem)

    return ScanResult(
        pairs=pairs,
        jpg_count=jpg_count,
        raw_count=raw_count,
        unsupported_count=len(unsupported),
        unsupported_files=unsupported,
    )
