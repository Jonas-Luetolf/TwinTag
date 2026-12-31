"""
Runtime model for one image (JPG, RAW, or a JPG+RAW pair).

Held in memory for the whole editing session. Only after user
confirmation does it turn into DB rows (database.models.Photo/PhotoTag)
and actual file renames.

No hardcoded image attributes (like the old "Loktyp"/"Loknummer") -
everything goes through `tag_values`, matching the tags defined in the
database (see database.models.TagDefinition).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

from twintag.image_processing.exif_reader import get_capture_datetime


@dataclass
class ImagePair:
    """
    A file group that shares a filename: JPG+RAW pair, lone JPG, or lone
    RAW. At least one path is set - which one depends on what the
    scanner (scanner.scan_folder()) found on disk.
    """

    stem: str                        # filename without extension, e.g. "IMG_1234"
    jpg_path: Optional[Path] = None
    raw_path: Optional[Path] = None

    capture_datetime: Optional[datetime] = None
    capture_time_source: str = "unknown"  # "exif" or "filesystem"

    # Set during scan if the filename already matches the target
    # YYYYMMDD_ID(...) format (see scanner.detect_existing_format).
    # existing_date/existing_id come from the filename, not EXIF, so the
    # already-assigned ID stays known even if this file is skipped.
    already_formatted: bool = False
    existing_date: Optional[date] = None
    existing_id: Optional[int] = None

    # Tag name -> entered value. Always has all currently defined tags
    # as keys (empty values included) so ordering matches the DB.
    tag_values: Dict[str, str] = field(default_factory=dict)
    # Tag name -> include this value in the filename? Always True for
    # required tags. For optional tags, asked once at the end.
    tag_include_in_filename: Dict[str, bool] = field(default_factory=dict)

    marked_delete: bool = False
    drop_raw: bool = False  # keep only the JPG, delete the RAW on finishing
    edited: bool = False

    # Set only after final ID assignment
    assigned_id: Optional[int] = None
    new_stem: Optional[str] = None

    @property
    def has_raw(self) -> bool:
        return self.raw_path is not None

    @property
    def has_jpg(self) -> bool:
        return self.jpg_path is not None

    @property
    def all_paths(self) -> List[Path]:
        """All paths that actually exist (JPG and/or RAW)."""
        return [p for p in (self.jpg_path, self.raw_path) if p is not None]

    @property
    def display_path(self) -> Path:
        """Path used for preview/display: JPG if present, else RAW."""
        return self.jpg_path if self.jpg_path is not None else self.raw_path

    @property
    def capture_date(self):
        """Date only (no time), used to group images by capture day."""
        if self.capture_datetime is None:
            return None
        return self.capture_datetime.date()

    def ensure_capture_datetime(self) -> None:
        """
        Loads and caches the capture time if not already known.

        scanner.scan_folder() skips this on purpose (one exiftool call
        per image would be slow for large folders). Loaded lazily
        instead: once when an image is shown (ImageViewer.load_pair),
        and as a safety net in renamer.assign_ids_and_new_names() for
        any pair that was never shown - IDs/filenames are only decided
        there anyway.
        """
        if self.capture_datetime is not None:
            return
        self.capture_datetime, self.capture_time_source = get_capture_datetime(
            self.display_path
        )

    def missing_required_tags(self, required_tag_names: list[str]) -> list[str]:
        """Names of required tags that are still empty."""
        return [
            name
            for name in required_tag_names
            if not self.tag_values.get(name, "").strip()
        ]

    def snapshot(self) -> dict:
        """Copy of the editable fields, for undo."""
        return {
            "tag_values": dict(self.tag_values),
            "tag_include_in_filename": dict(self.tag_include_in_filename),
            "marked_delete": self.marked_delete,
            "edited": self.edited,
            "drop_raw": self.drop_raw,
        }

    def restore(self, snapshot: dict) -> None:
        """Restores editable fields from a snapshot (undo)."""
        self.tag_values = dict(snapshot["tag_values"])
        self.tag_include_in_filename = dict(snapshot["tag_include_in_filename"])
        self.marked_delete = snapshot["marked_delete"]
        self.edited = snapshot["edited"]
        self.drop_raw = snapshot["drop_raw"]
