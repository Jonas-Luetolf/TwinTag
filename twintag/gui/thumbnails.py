"""
Shared pixmap/thumbnail helpers for ImagePair previews.

`load_full_pixmap()` is the single place that knows how to get a
preview pixmap for a pair (JPG directly, or the camera preview
embedded in a lone RAW via exiftool) - used by both the full-size
viewer (gui.image_viewer.ImageViewer) and the tile gallery
(gui.gallery_tab.GalleryTab) so there is only one code path to
maintain.

Badge compositing (`compose_badge`) draws the small tagged/
marked-for-deletion indicator used on gallery tiles directly onto a
copy of the thumbnail pixmap.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap

from twintag.gui.theme import ACCENT, DANGER
from twintag.image_processing.exif_reader import extract_embedded_preview
from twintag.models.image_pair import ImagePair


def load_full_pixmap(pair: ImagePair) -> Optional[QPixmap]:
    """
    Loads the unscaled preview for `pair`: the JPG if present, else the
    RAW file's embedded camera preview (kept in memory only, never
    written to disk). None if neither worked.
    """
    if pair.jpg_path is not None:
        pixmap = QPixmap(str(pair.jpg_path))
        return pixmap if not pixmap.isNull() else None

    preview_bytes = extract_embedded_preview(pair.raw_path)
    if preview_bytes is None:
        return None
    pixmap = QPixmap()
    if not pixmap.loadFromData(preview_bytes):
        return None
    return pixmap


def make_thumbnail(pixmap: QPixmap, size: int) -> QPixmap:
    """Scales `pixmap` to fit a `size` x `size` square, keeping aspect ratio."""
    return pixmap.scaled(
        size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation
    )


def compose_badge(pixmap: QPixmap, marked_delete: bool, edited: bool) -> QPixmap:
    """
    Returns a copy of `pixmap` with a small status badge drawn in the
    bottom-right corner: red if marked for deletion (takes priority
    over "tagged"), mint/teal check if tagged (edited, not marked for
    deletion), otherwise the pixmap is returned unchanged.
    """
    if not marked_delete and not edited:
        return pixmap
    if pixmap.isNull():
        return pixmap

    result = QPixmap(pixmap)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)

    diameter = max(14, min(result.width(), result.height()) // 4)
    margin = 4
    x = result.width() - diameter - margin
    y = result.height() - diameter - margin

    color = QColor(DANGER) if marked_delete else QColor(ACCENT)
    painter.setBrush(QBrush(color))
    painter.setPen(QPen(QColor("#1b1b1f"), 2))
    painter.drawEllipse(x, y, diameter, diameter)

    painter.setPen(QPen(QColor("#1b1b1f"), 2))
    cx, cy = x + diameter / 2, y + diameter / 2
    if marked_delete:
        offset = diameter * 0.22
        painter.drawLine(cx - offset, cy - offset, cx + offset, cy + offset)
        painter.drawLine(cx - offset, cy + offset, cx + offset, cy - offset)
    else:
        painter.drawLine(cx - diameter * 0.22, cy, cx - diameter * 0.04, cy + diameter * 0.2)
        painter.drawLine(cx - diameter * 0.04, cy + diameter * 0.2, cx + diameter * 0.26, cy - diameter * 0.22)

    painter.end()
    return result
