"""
Background thumbnail decoding for gui.gallery_tab.GalleryTab.

Decoding a pair's preview (a JPG read, or - for a lone RAW - the
exiftool subprocess call that extracts its embedded camera preview,
see gui.thumbnails.load_full_image) is slow enough per image that
doing it on the GUI thread, even split into small deferred chunks via
QTimer, still caused noticeable stutter/blocking for a folder with
many images. ThumbnailLoader runs that decoding on a small pool of
worker threads instead, so the GUI (including starting to tag images
in the "Bearbeiten" tab right away) stays fully responsive while a
folder's previews are still loading.

This is a deliberate, scoped exception to the project's "no threading"
convention (see CLAUDE.md Code-Stil) - needed here specifically so
tagging isn't blocked by gallery thumbnail generation.

Thread-safety: worker threads only ever build/scale a QImage (see
gui.thumbnails.load_full_image/make_thumbnail_image), never a QPixmap
- QPixmap must only be touched on the GUI thread. GalleryTab converts
the QImage it receives via `thumbnail_ready` to QPixmap itself, on the
GUI thread.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from twintag.gui.thumbnails import load_full_image, make_thumbnail_image
from twintag.models.image_pair import ImagePair


class _TaskSignals(QObject):
    # pair_id, thumbnail (None if loading failed). pair_id is id(pair),
    # a memory address that can exceed the 32-bit C++ "int" a Signal(int, ...)
    # would marshal it as (OverflowError on 64-bit systems) - "object"
    # passes it through as a plain Python int instead.
    done = Signal(object, object)


class _ThumbnailTask(QRunnable):
    def __init__(self, pair: ImagePair, size: int, signals: _TaskSignals):
        super().__init__()
        self._pair = pair
        self._size = size
        self._signals = signals

    def run(self) -> None:
        image = load_full_image(self._pair)
        thumbnail = make_thumbnail_image(image, self._size) if image is not None else None
        self._signals.done.emit(id(self._pair), thumbnail)


class ThumbnailLoader(QObject):
    """
    Queues thumbnail decoding for pairs on a shared, size-limited
    QThreadPool. `thumbnail_ready(pair_id, QImage | None)` fires on
    the GUI thread as each one finishes - completion order does NOT
    match submission order.
    """

    thumbnail_ready = Signal(object, object)

    def __init__(self, parent=None, max_thread_count: int = 4):
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max_thread_count)
        # A plain QRunnable can't emit signals itself (it isn't a
        # QObject) - one shared _TaskSignals instance (living on the
        # GUI thread, like this loader) relays every task's result.
        self._signals = _TaskSignals()
        self._signals.done.connect(self.thumbnail_ready)

    def submit(self, pair: ImagePair, size: int) -> None:
        self._pool.start(_ThumbnailTask(pair, size, self._signals))

    def cancel_pending(self) -> None:
        """Drops queued tasks; already running ones still report back."""
        self._pool.clear()
