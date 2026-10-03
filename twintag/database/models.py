"""
Persistent data models that map 1:1 to the SQLite tables (see
database.database.Database for the schema).

Deliberately generic: no hardcoded fields like "Loktyp"/"Loknummer".
Instead, every image attribute is a freely defined "tag" (see
TagDefinition and PhotoTag). Each tag can be marked required or
optional when the database is created (see
gui.create_db_dialog.CreateDatabaseDialog), so the tool works for any
kind of photo collection, not just trainspotting.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class TagDefinition:
    """
    A defined tag type (table `tags`).

    `required=True`: must be filled in for every image, and is always
    added to the filename automatically. `required=False`: optional;
    whether an entered value goes into the filename is asked once at
    the end of editing.
    """

    id: Optional[int]
    name: str
    required: bool = False
    usage_count: int = 0
    last_used: Optional[str] = None  # ISO timestamp string


@dataclass
class PhotoTag:
    """A tag's value for one specific photo (table `photo_tags`)."""

    id: Optional[int]
    photo_id: int
    tag_id: int
    value: str
    include_in_filename: bool = False


@dataclass
class Photo:
    """
    A kept, fully processed photo (table `photos`).

    JPG and RAW fields are both optional (never both None at once) -
    JPG+RAW pairs, lone JPGs, and lone RAWs are all supported (see
    models.image_pair.ImagePair).
    """

    id: Optional[int]

    original_jpg_name: Optional[str]
    original_raw_name: Optional[str]

    original_jpg_path: Optional[str]
    original_raw_path: Optional[str]

    new_filename: str  # base name without extension, e.g. 20260708_001_Re460_460012

    # Full path AFTER renaming - where the file actually lives now.
    current_jpg_path: Optional[str]
    current_raw_path: Optional[str]

    capture_datetime: Optional[str]  # ISO timestamp string

    created: str  # ISO timestamp string
