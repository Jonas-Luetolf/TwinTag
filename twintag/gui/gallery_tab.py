"""
Gallery tab ("Übersicht"): explorer-like tile view of every image in
the current editing session (gui.editing_panel.EditingPanel.pairs).

- Single/Ctrl/Shift click selects tiles (for batch tagging), exactly
  like a file manager.
- Double-click opens that image directly in the "Bearbeiten" tab, at
  its place in the normal walkthrough (see
  EditingPanel.jump_to_index) - Prev/Next etc. keep working normally
  from there; double-click only moves the cursor, it doesn't start a
  separate "single image" mode.
- "Bearbeitung starten/fortsetzen" jumps to the first not-yet-edited
  image (EditingPanel.start_walkthrough).
- "Batch benennen" (enabled from 2 selected tiles) tags the first
  selected image, then copies its tags onto the rest
  (EditingPanel.start_batch) - see editing_panel.py for the actual
  copy logic; this tab only gathers the selection.

Each tile shows a thumbnail with a small status badge (see
gui.thumbnails.compose_badge): red if marked for deletion (takes
priority), mint/teal if already tagged, nothing otherwise.
"""

from __future__ import annotations

from typing import Dict, List

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twintag.gui.thumbnails import compose_badge, load_full_pixmap, make_thumbnail
from twintag.models.image_pair import ImagePair

_THUMBNAIL_SIZE = 160


class GalleryTab(QWidget):
    """Tile overview of the current session's images - see module docstring."""

    open_image_requested = Signal(int)
    batch_requested = Signal(list)
    walkthrough_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pairs: List[ImagePair] = []
        # Thumbnail cache keyed by id(pair) - avoids reloading/re-running
        # exiftool for a pair whose preview was already generated. Only
        # the plain thumbnail is cached, never the badge (see
        # _tile_icon) - the badge reflects live tag/delete state and
        # must be recomposed on every refresh.
        self._thumbnail_cache: Dict[int, QPixmap] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        heading = QLabel("Übersicht")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        self.status_label = QLabel(
            "Keine Bilder geladen - importiere zuerst einen Ordner."
        )
        self.status_label.setObjectName("subtleLabel")
        layout.addWidget(self.status_label)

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

        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.walkthrough_button = QPushButton("Bearbeitung starten/fortsetzen")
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

    # Public API

    def refresh(self, pairs: List[ImagePair]) -> None:
        """Rebuilds the tile list from `pairs` (the current session's images)."""
        self._pairs = list(pairs)

        # Drop thumbnails for pairs no longer part of the session, so
        # the cache doesn't grow across sessions.
        live_ids = {id(p) for p in self._pairs}
        for stale_id in list(self._thumbnail_cache):
            if stale_id not in live_ids:
                del self._thumbnail_cache[stale_id]

        self.list_widget.clear()

        if not self._pairs:
            self.status_label.setText(
                "Keine Bilder geladen - importiere zuerst einen Ordner."
            )
            self.batch_button.setEnabled(False)
            return

        edited_count = sum(1 for p in self._pairs if p.edited and not p.marked_delete)
        delete_count = sum(1 for p in self._pairs if p.marked_delete)
        self.status_label.setText(
            f"{len(self._pairs)} Bilder - {edited_count} getaggt, "
            f"{delete_count} zum Löschen markiert."
        )

        for pair in self._pairs:
            item = QListWidgetItem(self._tile_icon(pair), pair.stem)
            item.setToolTip(" + ".join(p.name for p in pair.all_paths))
            item.setData(Qt.UserRole, id(pair))
            self.list_widget.addItem(item)

        self._update_batch_button()

    # Thumbnails

    def _tile_icon(self, pair: ImagePair) -> QIcon:
        cache_key = id(pair)
        base_pixmap = self._thumbnail_cache.get(cache_key)
        if base_pixmap is None:
            full_pixmap = load_full_pixmap(pair)
            base_pixmap = (
                make_thumbnail(full_pixmap, _THUMBNAIL_SIZE)
                if full_pixmap is not None
                else QPixmap()
            )
            self._thumbnail_cache[cache_key] = base_pixmap

        if base_pixmap.isNull():
            return QIcon()
        return QIcon(compose_badge(base_pixmap, pair.marked_delete, pair.edited))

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
