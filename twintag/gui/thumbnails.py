"""
Shared pixmap/thumbnail helpers for ImagePair previews.

`load_full_image()` is the single place that knows how to get a
preview for a pair (JPG directly, or the camera preview embedded in a
lone RAW via exiftool). It returns a QImage, not a QPixmap: QImage is
safe to create/scale on a background thread, QPixmap is NOT (GUI
thread only) - this matters because gui.thumbnail_loader.ThumbnailLoader
decodes thumbnails on worker threads to keep the gallery from blocking
the UI while a folder's previews load. `load_full_pixmap()` is a thin
GUI-thread convenience wrapper around it for gui.image_viewer.ImageViewer,
which always runs on the GUI thread already.

Badge compositing (`compose_badge`) draws the small tagged/
marked-for-deletion indicator used on gallery tiles directly onto a
copy of the thumbnail pixmap - this always happens on the GUI thread
(gui.gallery_tab.GalleryTab, after converting a loaded QImage to
QPixmap), never inside a worker thread.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QImageIOHandler,
    QImageReader,
    QPainter,
    QPen,
    QPixmap,
    QTransform,
)

from twintag.gui.theme import ACCENT, DANGER
from twintag.image_processing.exif_reader import (
    extract_embedded_preview,
    read_orientation,
)
from twintag.models.image_pair import ImagePair

# EXIF orientation -> clockwise degrees (mirrored variants don't occur
# with cameras).
_ROTATION = {3: 180, 6: 90, 8: 270}


def load_full_image(pair: ImagePair) -> Optional[QImage]:
    """
    Loads the unscaled preview for `pair` as a QImage: the JPG if
    present, else the RAW file's embedded camera preview (kept in
    memory only, never written to disk). None if neither worked.

    Thread-safe (QImage, not QPixmap) - safe to call from a worker
    thread, see gui.thumbnail_loader.
    """
    if pair.jpg_path is not None:
        reader = QImageReader(str(pair.jpg_path))
        reader.setAutoTransform(True)  # portrait shots
        image = reader.read()
        return image if not image.isNull() else None

    preview_bytes = extract_embedded_preview(pair.raw_path)
    if preview_bytes is None:
        return None
    data = QByteArray(preview_bytes)
    buffer = QBuffer(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer)
    reader.setAutoTransform(True)
    has_own_orientation = (
        reader.transformation() != QImageIOHandler.Transformation.TransformationNone
    )
    image = reader.read()
    if image.isNull():
        return None
    if not has_own_orientation:
        # Previews usually carry none; the RAW itself knows it.
        degrees = _ROTATION.get(read_orientation(pair.raw_path))
        if degrees:
            image = image.transformed(QTransform().rotate(degrees))
    return image


def load_full_pixmap(pair: ImagePair) -> Optional[QPixmap]:
    """
    GUI-thread convenience wrapper around load_full_image() - do not
    call this from a worker thread (QPixmap is GUI-thread only).
    """
    image = load_full_image(pair)
    return QPixmap.fromImage(image) if image is not None else None


def make_thumbnail_image(image: QImage, size: int) -> QImage:
    """Scales `image` to fit a `size` x `size` square, keeping aspect ratio."""
    return image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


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

    # The painter works in logical pixels, width()/height() don't.
    size = result.deviceIndependentSize()
    diameter = max(14, int(min(size.width(), size.height())) // 4)
    margin = 4
    x = size.width() - diameter - margin
    y = size.height() - diameter - margin

    color = QColor(DANGER) if marked_delete else QColor(ACCENT)
    painter.setBrush(QBrush(color))
    painter.setPen(QPen(QColor("#1b1b1f"), 2))
    painter.drawEllipse(QRectF(x, y, diameter, diameter))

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
