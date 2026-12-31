"""
Overview page of the "Taggen" tab: explorer-like tile view of every image in
the current editing session (gui.editing_panel.EditingPanel.pairs).

- Single/Ctrl/Shift click selects tiles (for batch tagging), exactly
  like a file manager.
- Double-click opens that image in the editor page, at
  its place in the normal walkthrough (see
  EditingPanel.jump_to_index) - Prev/Next etc. keep working normally
  from there; double-click only moves the cursor, it doesn't start a
  separate "single image" mode.
- "Taggen starten/fortsetzen" jumps to the first not-yet-edited
  image (EditingPanel.start_walkthrough).
- "Batch benennen" (enabled from 2 selected tiles) tags the first
  selected image, then copies its tags onto the rest
  (EditingPanel.start_batch) - see editing_panel.py for the actual
  copy logic; this tab only gathers the selection.
- Entf/Delete with one or more tiles selected marks all of them for
  deletion directly, or unmarks them if all already are
  (EditingPanel.mark_pairs_deleted) - no need to
  open the editor just to delete-mark images.
- "Abschließen"/"Früh abschließen" finish the session from here
  (EditingPanel.finish_editing).

Each tile shows a thumbnail with a small status badge (see
gui.thumbnails.compose_badge): red if marked for deletion (takes
priority), mint/teal if already tagged, nothing otherwise.

Thumbnails load in the BACKGROUND (gui.thumbnail_loader.ThumbnailLoader,
a small worker-thread pool), not on the GUI thread: tiles appear
immediately with a placeholder icon and get their real thumbnail as
soon as a worker finishes decoding it, while the rest of the app -
including opening the editor and tagging - stays fully
responsive. A progress bar shows how many are still loading.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twintag.gui.thumbnail_loader import ThumbnailLoader
from twintag.gui.thumbnails import compose_badge
from twintag.models.image_pair import ImagePair

_THUMBNAIL_SIZE = 160


class GalleryTab(QWidget):
    """Tile overview of the current session's images - see module docstring."""

    open_image_requested = Signal(int)
    batch_requested = Signal(list)
    walkthrough_requested = Signal()
    delete_requested = Signal(list)
    finish_requested = Signal(bool)  # only_processed

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pairs: List[ImagePair] = []
        # Thumbnail cache keyed by id(pair) - avoids redecoding a
        # pair's preview once a background task has already finished
        # it. Only the plain thumbnail is cached, never the badge (see
        # _badged_icon) - the badge reflects live tag/delete state and
        # must be recomposed on every refresh.
        self._thumbnail_cache: Dict[int, QPixmap] = {}
        # id(pair) -> its QListWidgetItem, for the current refresh()
        # only - lets a background task's result find its tile again.
        self._items_by_id: Dict[int, QListWidgetItem] = {}
        # id(pair)s with a background decode task already submitted
        # and not yet finished - avoids resubmitting the same pair's
        # thumbnail task again on every refresh() while it's pending.
        self._in_flight: set = set()
        self._pending_thumbnail_count = 0
        self._total_thumbnail_count = 0
        self._placeholder_icon = QIcon(self._make_placeholder_pixmap())

        self._loader = ThumbnailLoader(self)
        self._loader.thumbnail_ready.connect(self._on_thumbnail_ready)

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        heading = QLabel("Taggen")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        self.status_label = QLabel(
            "Keine Bilder geladen - importiere zuerst einen Ordner."
        )
        self.status_label.setObjectName("subtleLabel")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFormat("Vorschaubilder werden geladen... %v/%m")
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.list_widget = QListWidget()
        self.list_widget.setViewMode(QListWidget.IconMode)
        self.list_widget.setIconSize(QSize(_THUMBNAIL_SIZE, _THUMBNAIL_SIZE))
        self.list_widget.setGridSize(QSize(_THUMBNAIL_SIZE + 24, _THUMBNAIL_SIZE + 44))
        self.list_widget.setResizeMode(QListWidget.Adjust)
        self.list_widget.setMovement(QListWidget.Static)
        self.list_widget.setWrapping(True)
        self.list_widget.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list_widget.setWordWrap(True)
        self.list_widget.itemSelectionChanged.connect(self._update_batch_button)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget, stretch=1)

        # Entf marks every currently selected tile for deletion - only
        # while this tab actually has focus (WidgetWithChildrenShortcut),
        # same reasoning as EditingPanel's shortcuts (CLAUDE.md pitfall 5).
        delete_shortcut = QShortcut(
            QKeySequence(Qt.Key_Delete), self, activated=self._on_delete_shortcut
        )
        delete_shortcut.setContext(Qt.WidgetWithChildrenShortcut)

        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.walkthrough_button = QPushButton("Taggen starten/fortsetzen")
        self.walkthrough_button.setObjectName("primaryButton")
        self.walkthrough_button.clicked.connect(self._on_walkthrough_clicked)
        button_row.addWidget(self.walkthrough_button)

        self.batch_button = QPushButton("Batch benennen")
        self.batch_button.setToolTip(
            "Wähle mindestens 2 Bilder aus (Strg+Klick/Umschalt+Klick), "
            "um die am ersten Bild eingegebenen Tags auf alle anderen "
            "ausgewählten Bilder zu übernehmen."
        )
        self.batch_button.setEnabled(False)
        self.batch_button.clicked.connect(self._on_batch_clicked)
        button_row.addWidget(self.batch_button)

        layout.addLayout(button_row)

        finish_row = QHBoxLayout()
        finish_row.setSpacing(10)
        self.finish_button = QPushButton("Abschließen")
        self.finish_button.clicked.connect(
            lambda: self.finish_requested.emit(False)
        )
        finish_row.addWidget(self.finish_button)
        self.finish_processed_button = QPushButton("Früh abschließen")
        self.finish_processed_button.setToolTip(
            "Verarbeitet nur Bilder, die bereits getaggt oder zum Löschen "
            "markiert wurden."
        )
        self.finish_processed_button.clicked.connect(
            lambda: self.finish_requested.emit(True)
        )
        finish_row.addWidget(self.finish_processed_button)
        layout.addLayout(finish_row)
        self._set_session_buttons_enabled(False)

    def _set_session_buttons_enabled(self, enabled: bool) -> None:
        for button in (
            self.walkthrough_button,
            self.finish_button,
            self.finish_processed_button,
        ):
            button.setEnabled(enabled)

    # Public API

    def refresh(self, pairs: List[ImagePair]) -> None:
        """
        Rebuilds the tile list from `pairs` (the current session's
        images). Tiles show immediately with a placeholder icon;
        thumbnails not yet cached are queued on the background loader
        (see module docstring) instead of being decoded here.
        """
        self._pairs = list(pairs)

        # Drop thumbnails/in-flight bookkeeping for pairs no longer
        # part of the session, so neither grows unbounded across
        # sessions. A task already running for one of these still
        # finishes - _on_thumbnail_ready() simply finds no tile for it
        # anymore and ignores the result.
        live_ids = {id(p) for p in self._pairs}
        for stale_id in list(self._thumbnail_cache):
            if stale_id not in live_ids:
                del self._thumbnail_cache[stale_id]
        self._in_flight &= live_ids

        self.list_widget.clear()
        self._items_by_id = {}
        self._set_session_buttons_enabled(bool(self._pairs))

        if not self._pairs:
            self._pending_thumbnail_count = 0
            self._total_thumbnail_count = 0
            self.status_label.setText(
                "Keine Bilder geladen - importiere zuerst einen Ordner."
            )
            self.batch_button.setEnabled(False)
            self._update_progress()
            return

        pending: List[ImagePair] = []
        for pair in self._pairs:
            cached = self._thumbnail_cache.get(id(pair))
            icon = (
                self._badged_icon(cached, pair)
                if cached is not None
                else self._placeholder_icon
            )
            if cached is None:
                pending.append(pair)

            item = QListWidgetItem(icon, pair.stem)
            item.setToolTip(" + ".join(p.name for p in pair.all_paths))
            item.setData(Qt.UserRole, id(pair))
            self.list_widget.addItem(item)
            self._items_by_id[id(pair)] = item

        self._pending_thumbnail_count = len(pending)
        self._total_thumbnail_count = len(pending)
        self._update_status_label()
        self._update_progress()
        self._update_batch_button()

        for pair in pending:
            if id(pair) in self._in_flight:
                continue  # already queued from a previous refresh(), let it finish
            self._in_flight.add(id(pair))
            self._loader.submit(pair, round(_THUMBNAIL_SIZE * self.devicePixelRatioF()))

    # Thumbnails

    @staticmethod
    def _make_placeholder_pixmap() -> QPixmap:
        pixmap = QPixmap(_THUMBNAIL_SIZE, _THUMBNAIL_SIZE)
        pixmap.fill(QColor("#232329"))
        return pixmap

    @staticmethod
    def _badged_icon(base_pixmap: QPixmap, pair: ImagePair) -> QIcon:
        if base_pixmap.isNull():
            return QIcon()
        return QIcon(compose_badge(base_pixmap, pair.marked_delete, pair.edited))

    def _on_thumbnail_ready(self, pair_id: int, thumbnail: Optional[QImage]) -> None:
        self._in_flight.discard(pair_id)

        pixmap = QPixmap.fromImage(thumbnail) if thumbnail is not None else QPixmap()
        pixmap.setDevicePixelRatio(self.devicePixelRatioF())
        self._thumbnail_cache[pair_id] = pixmap

        item = self._items_by_id.get(pair_id)
        if item is None:
            return  # pair no longer part of the current refresh() - nothing to update

        pair = next((p for p in self._pairs if id(p) == pair_id), None)
        if pair is not None and not pixmap.isNull():
            item.setIcon(self._badged_icon(pixmap, pair))

        self._pending_thumbnail_count = max(0, self._pending_thumbnail_count - 1)
        self._update_progress()

    # Status line / progress bar

    def _update_status_label(self) -> None:
        edited_count = sum(1 for p in self._pairs if p.edited and not p.marked_delete)
        delete_count = sum(1 for p in self._pairs if p.marked_delete)
        self.status_label.setText(
            f"{len(self._pairs)} Bilder - {edited_count} getaggt, "
            f"{delete_count} zum Löschen markiert."
        )

    def _update_progress(self) -> None:
        if self._pending_thumbnail_count <= 0 or self._total_thumbnail_count <= 0:
            self.progress_bar.setVisible(False)
            return
        self.progress_bar.setVisible(True)
        self.progress_bar.setMaximum(self._total_thumbnail_count)
        self.progress_bar.setValue(
            self._total_thumbnail_count - self._pending_thumbnail_count
        )

    # Interaction

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        pair_id = item.data(Qt.UserRole)
        index = next((i for i, p in enumerate(self._pairs) if id(p) == pair_id), None)
        if index is not None:
            self.open_image_requested.emit(index)

    def _update_batch_button(self) -> None:
        self.batch_button.setEnabled(len(self.list_widget.selectedItems()) >= 2)

    def _on_walkthrough_clicked(self) -> None:
        self.walkthrough_requested.emit()

    def _on_batch_clicked(self) -> None:
        selected_ids = {
            item.data(Qt.UserRole) for item in self.list_widget.selectedItems()
        }
        if len(selected_ids) < 2:
            return
        # Keep the session's natural order (not click order) so "the
        # first image" is well-defined and stable.
        selected_pairs = [p for p in self._pairs if id(p) in selected_ids]
        self.batch_requested.emit(selected_pairs)

    def _on_delete_shortcut(self) -> None:
        selected_ids = {
            item.data(Qt.UserRole) for item in self.list_widget.selectedItems()
        }
        if not selected_ids:
            return
        selected_pairs = [p for p in self._pairs if id(p) in selected_ids]
        self.delete_requested.emit(selected_pairs)
