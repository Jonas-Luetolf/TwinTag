"""
Runs the final processing step:

1. Remove files marked for deletion
2. Assign IDs per capture day (width adapts to how many images share
   that day)
3. Build new filenames:
   YYYYMMDD_ID[_REQUIREDTAG1][_REQUIREDTAG2...][_OPTIONALTAG...]
   in tag definition order. Empty values are skipped entirely (no
   placeholder). Required tags are always included; optional tags only
   if the user opted in for that tag type.
4. Rename files on disk (JPG and/or RAW, whichever this pair has)

IDs are assigned AFTER deletion on purpose (see spec).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, List, Optional

from twintag.database.models import TagDefinition
from twintag.models.image_pair import ImagePair

# Characters that are problematic in filenames on any supported
# platform (Windows is the strictest).
_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


def sanitize_filename_part(value: str) -> str:
    """Removes/replaces characters not allowed in filenames."""
    value = value.strip()
    value = _INVALID_FILENAME_CHARS.sub("_", value)
    value = value.replace(" ", "_")
    return value


def delete_marked_pairs(
    pairs: List[ImagePair],
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> List[Path]:
    """
    Deletes the files of every pair marked `marked_delete` (JPG and RAW
    together) and returns the paths actually deleted (for logging).

    `on_progress(done, total)`, if given, is called once per marked
    pair (not once per file) after it's been handled, so a caller can
    drive a progress bar for large delete batches.
    """
    deleted: List[Path] = []
    marked_pairs = [p for p in pairs if p.marked_delete]
    for index, pair in enumerate(marked_pairs, start=1):
        for path in (pair.jpg_path, pair.raw_path):
            if path is None:
                continue
            try:
                path.unlink(missing_ok=True)
                deleted.append(path)
            except OSError as exc:
                raise OSError(f"Konnte Datei nicht löschen: {path} ({exc})") from exc
        if on_progress is not None:
            on_progress(index, len(marked_pairs))
    return deleted


def delete_dropped_raws(pairs: List[ImagePair]) -> None:
    """
    Deletes the RAW of every pair marked `drop_raw` and clears its
    raw_path, so only the JPG is renamed and recorded afterwards. A
    pair without a JPG is left alone - its RAW is the only copy.
    """
    for pair in pairs:
        if not (pair.drop_raw and pair.has_jpg and pair.has_raw):
            continue
        try:
            pair.raw_path.unlink(missing_ok=True)
        except OSError as exc:
            raise OSError(
                f"Konnte Datei nicht löschen: {pair.raw_path} ({exc})"
            ) from exc
        pair.raw_path = None


def validate_required_tags(
    pairs: List[ImagePair], tag_definitions: List[TagDefinition]
) -> List[tuple]:
    """
    Checks that every pair has all required tags filled in.

    Returns a list of (pair, [missing_tag_names]) - only for pairs
    with something actually missing. Empty list means everything is
    complete.
    """
    required_names = [t.name for t in tag_definitions if t.required]
    if not required_names:
        return []

    missing: List[tuple] = []
    for pair in pairs:
        gaps = pair.missing_required_tags(required_names)
        if gaps:
            missing.append((pair, gaps))
    return missing


def assign_ids_and_new_names(
    pairs: List[ImagePair],
    tag_definitions: List[TagDefinition],
    date_offsets: Dict = None,
) -> None:
    """
    Assigns IDs per capture day and sets pair.assigned_id and
    pair.new_stem on each pair.

    `date_offsets` (optional): {date: highest_already_assigned_id}.
    If a date is found here (e.g. because the folder has files already
    in the target format that are NOT being re-tagged), ID assignment
    for that date starts after this number instead of at 1 - avoiding
    collisions with existing files of the same capture day.

    Leading-zero width is chosen dynamically so all IDs for a given day
    are the same length, accounting for the highest ID actually
    assigned (including any offset).

    A tag value is only added to the filename if it's actually set (no
    placeholder for empty fields). Required tags are always included;
    optional tags only if pair.tag_include_in_filename[name] is True
    (asked once at the end of editing). Filename order follows tag
    definition order.

    Expects a list of already-cleaned pairs (not deleted, not skipped).
    Sort order within a day: EXIF capture time, else file creation time
    (already baked into capture_datetime).
    """
    date_offsets = date_offsets or {}
    by_date: dict = defaultdict(list)
    for pair in pairs:
        # Safety net: capture time is normally already known here,
        # since every image gets it loaded when shown for tagging (see
        # ImagePair.ensure_capture_datetime). For any pair that somehow
        # skipped that, it's loaded now at the latest - ID and filename
        # are only finalized at this point anyway.
        pair.ensure_capture_datetime()
        by_date[pair.capture_date].append(pair)

    for date, day_pairs in by_date.items():
        day_pairs.sort(key=lambda p: (p.capture_datetime, p.stem))
        start = date_offsets.get(date, 0)
        # Width must fit the highest ID actually assigned this day
        # (including any offset from pre-existing files).
        highest_id = start + len(day_pairs)
        width = max(1, len(str(highest_id)))
        date_str = date.strftime("%Y%m%d")

        for offset, pair in enumerate(day_pairs, start=1):
            index = start + offset
            pair.assigned_id = index

            parts = [date_str, str(index).zfill(width)]

            for tag_def in tag_definitions:
                value = pair.tag_values.get(tag_def.name, "").strip()
                if not value:
                    continue
                if not tag_def.required and not pair.tag_include_in_filename.get(
                    tag_def.name, False
                ):
                    continue
                parts.append(sanitize_filename_part(value))

            pair.new_stem = "_".join(parts)


def rename_pairs_on_disk(
    pairs: List[ImagePair],
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> None:
    """
    Renames JPG and RAW files to pair.new_stem.

    Requires assign_ids_and_new_names() to have been called first.

    `on_progress(done, total)`, if given, is called once per pair
    after it's been renamed, so a caller can drive a progress bar for
    large rename batches.
    """
    for index, pair in enumerate(pairs, start=1):
        if pair.new_stem is None:
            raise ValueError(f"Keine neue ID für Paar {pair.stem} vergeben.")

        if pair.jpg_path is not None:
            new_jpg_path = pair.jpg_path.with_name(pair.new_stem + pair.jpg_path.suffix)
            pair.jpg_path.rename(new_jpg_path)
            pair.jpg_path = new_jpg_path

        if pair.raw_path is not None:
            new_raw_path = pair.raw_path.with_name(
                pair.new_stem + pair.raw_path.suffix
            )
            pair.raw_path.rename(new_raw_path)
            pair.raw_path = new_raw_path

        if on_progress is not None:
            on_progress(index, len(pairs))


def finalize_pairs(
    pairs: List[ImagePair],
    on_progress: Optional[Callable[[int, int], None]] = None,
):
    """
    Runs the first part of the final flow:
    1. remove deleted files
    2. return the remaining pairs

    Returns (kept_pairs, deleted_paths). IDs are NOT assigned here -
    that happens separately via assign_ids_and_new_names(), so the
    caller can show a summary in between. `on_progress` is forwarded
    to delete_marked_pairs().
    """
    deleted_paths = delete_marked_pairs(pairs, on_progress=on_progress)
    kept_pairs = [p for p in pairs if not p.marked_delete]
    return kept_pairs, deleted_paths
