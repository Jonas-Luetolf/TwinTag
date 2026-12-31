"""
Reads an image's capture time, and extracts a RAW file's embedded
preview image when needed (for showing a RAW without a matching JPG in
ImageViewer - see extract_embedded_preview()).

Uses the `exiftool` command-line tool. Since not every camera/app fills
DateTimeOriginal, several common EXIF time fields are tried in order
(see _EXIF_DATE_TAGS). If exiftool is missing, fails, or none of these
fields have a valid time, falls back to the filesystem creation time.

The time is used only for sorting and date grouping.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

# Order in which EXIF time fields are tried. DateTimeOriginal is the
# actual shutter time and takes priority. CreateDate is used by some
# cameras/phones instead or in addition. ModifyDate is the least
# reliable fallback (can change on edit), but still better than the
# filesystem date.
_EXIF_DATE_TAGS = ["DateTimeOriginal", "CreateDate", "ModifyDate"]

# Some cameras write all-zero values instead of leaving the field
# empty when no time is known - treated as "no valid value".
_INVALID_EXIF_VALUES = {"", "0000-00-00 00:00:00", "-", ":  :     :  :"}

# Order in which embedded preview tags are tried. PreviewImage exists
# on almost every CR2/CR3/ARW (often near full resolution, rendered by
# the camera's own JPEG engine - not identical to a real RAW converter,
# but fine for a tagging preview). ThumbnailImage is the fallback for
# files without a PreviewImage.
_EMBEDDED_PREVIEW_TAGS = ["PreviewImage", "ThumbnailImage"]

# JPEG files always start with this marker (SOI) - used as a sanity
# check that exiftool actually returned image data.
_JPEG_MAGIC = b"\xff\xd8"

# Cached result of whether exiftool is available at all.
_EXIFTOOL_AVAILABLE: Optional[bool] = None

# exiftool.exe is a console app on Windows - without CREATE_NO_WINDOW,
# every call briefly flashes its own console window since TwinTag has
# none (PyInstaller build with console=False). The flag doesn't exist
# on other platforms, hence the Windows-only branch.
_SUBPROCESS_KWARGS: dict = {}
if sys.platform == "win32":
    _SUBPROCESS_KWARGS["creationflags"] = subprocess.CREATE_NO_WINDOW


def exiftool_available() -> bool:
    """Checks (cached) whether the exiftool command is found on PATH."""
    global _EXIFTOOL_AVAILABLE
    if _EXIFTOOL_AVAILABLE is None:
        _EXIFTOOL_AVAILABLE = shutil.which("exiftool") is not None
    return _EXIFTOOL_AVAILABLE


def _read_exif_datetime(image_path: Path) -> Optional[datetime]:
    """
    Asks exiftool for the fields in _EXIF_DATE_TAGS (one call, in that
    order) and returns the first valid hit. None if exiftool is
    missing, fails, or no field has a valid time.

    Works for JPG and RAW (CR2/CR3/ARW) alike.
    """
    if not exiftool_available():
        return None
    try:
        result = subprocess.run(
            [
                "exiftool",
                *[f"-{tag}" for tag in _EXIF_DATE_TAGS],
                "-s3",  # values only, no field names
                "-d", "%Y-%m-%d %H:%M:%S",
                str(image_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            **_SUBPROCESS_KWARGS,
        )
    except (subprocess.SubprocessError, OSError):
        return None

    # -s3 prints one line per requested tag (empty if missing), in
    # request order.
    lines = result.stdout.splitlines()
    for line in lines:
        value = line.strip()
        if value in _INVALID_EXIF_VALUES:
            continue
        try:
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _file_creation_datetime(path: Path) -> datetime:
    """
    Best available file creation time as a fallback.

    Windows: st_ctime is the real creation time. macOS: st_birthtime.
    Linux has no reliable creation time, so st_mtime is used instead.
    """
    stat = path.stat()
    timestamp = getattr(stat, "st_birthtime", None)
    if timestamp is None:
        timestamp = stat.st_ctime if hasattr(stat, "st_ctime") else stat.st_mtime
    try:
        return datetime.fromtimestamp(timestamp)
    except (OverflowError, OSError, ValueError):
        return datetime.fromtimestamp(stat.st_mtime)


def extract_embedded_preview(raw_path: Path) -> Optional[bytes]:
    """
    Reads the best embedded preview from a RAW file (see
    _EMBEDDED_PREVIEW_TAGS) and returns its raw JPEG bytes - in memory
    only, no temp file. Callers (ImageViewer) load the bytes straight
    into a QPixmap and discard them afterwards.

    Returns None if exiftool is missing, fails, or the file has none
    of the known preview tags - the caller shows a placeholder text
    instead of a preview in that case.
    """
    if not exiftool_available():
        return None
    for tag in _EMBEDDED_PREVIEW_TAGS:
        try:
            result = subprocess.run(
                ["exiftool", "-b", f"-{tag}", str(raw_path)],
                capture_output=True,
                timeout=15,
                check=False,
                **_SUBPROCESS_KWARGS,
            )
        except (subprocess.SubprocessError, OSError):
            return None
        if result.returncode == 0 and result.stdout.startswith(_JPEG_MAGIC):
            return result.stdout
    return None


def read_orientation(image_path: Path) -> int:
    """EXIF orientation (1-8) of a file; 1 (upright) if unknown."""
    if not exiftool_available():
        return 1
    try:
        result = subprocess.run(
            ["exiftool", "-n", "-s3", "-Orientation", str(image_path)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            **_SUBPROCESS_KWARGS,
        )
        return int(result.stdout.strip())
    except (subprocess.SubprocessError, OSError, ValueError):
        return 1


def get_capture_datetime(image_path: Path) -> Tuple[datetime, str]:
    """
    Determines an image's capture time (JPG or RAW).

    Returns (datetime, source) where source is "exif" or "filesystem".
    """
    exif_dt = _read_exif_datetime(image_path)
    if exif_dt is not None:
        return exif_dt, "exif"
    return _file_creation_datetime(image_path), "filesystem"
