"""
Top-level window: a single QMainWindow holding four tabs.

    main.py
      └─ gui/main_window.py  MainWindow
           ├─ Tab "Start"       gui/start_tab.py       StartTab
           ├─ Tab "Übersicht"   gui/gallery_tab.py     GalleryTab
           ├─ Tab "Bearbeiten"  gui/editing_panel.py   EditingPanel
           └─ Tab "Datenbank"   gui/inspector_tab.py   InspectorTab

Only one editing session (one imported folder) is active at a time -
StartTab.import_button is disabled while EditingPanel has pairs loaded
(see _on_folder_import_requested/_on_session_finished). All three tabs
stay alive for the whole app lifetime; EditingPanel in particular is
created once and reused for every session via start_session(), not
recreated per folder.

This module only wires the tabs' signals together - the actual logic
lives in each tab (see their own module docstrings).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMainWindow, QTabWidget

from twintag.database.database import Database
from twintag.gui.editing_panel import EditingPanel
from twintag.gui.gallery_tab import GalleryTab
from twintag.gui.inspector_tab import InspectorTab
from twintag.gui.start_tab import StartTab
from twintag.models.image_pair import ImagePair

_START_TAB = 0
_GALLERY_TAB = 1
_EDIT_TAB = 2
_DATABASE_TAB = 3


class MainWindow(QMainWindow):
    """Single top-level window holding the Start/Übersicht/Bearbeiten/Datenbank tabs."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TwinTag")
        self.resize(1050, 820)

        self.start_tab = StartTab()
        self.gallery_tab = GalleryTab()
        self.editing_panel = EditingPanel()
        self.inspector_tab = InspectorTab()

        self._harmonize_tab_sizes()

        self.tabs = QTabWidget()
        self.tabs.addTab(self.start_tab, "Start")
        self.tabs.addTab(self.gallery_tab, "Übersicht")
        self.tabs.addTab(self.editing_panel, "Bearbeiten")
        self.tabs.addTab(self.inspector_tab, "Datenbank")
        self.setCentralWidget(self.tabs)

        self._connect_signals()

    def _harmonize_tab_sizes(self) -> None:
        """
        A QTabWidget's content area (internally a QStackedWidget) sizes
        itself from the CURRENTLY shown page only, not the largest of
        all pages. On a real platform (not the offscreen test platform,
        which skips this propagation) that makes the whole window
        visibly shrink/grow every time the user switches to a tab with
        a different natural size. Giving every tab page the same
        minimum size - the largest sizeHint among them - keeps the
        window's size stable across tab switches while it stays
        user-resizable (unlike setFixedSize()).
        """
        tabs = (
            self.start_tab,
            self.gallery_tab,
            self.editing_panel,
            self.inspector_tab,
        )
        max_width = max(tab.sizeHint().width() for tab in tabs)
        max_height = max(tab.sizeHint().height() for tab in tabs)
        for tab in tabs:
            tab.setMinimumSize(max_width, max_height)

    def _connect_signals(self) -> None:
        self.start_tab.folder_import_requested.connect(
            self._on_folder_import_requested
        )
        self.start_tab.database_changed.connect(self.inspector_tab.set_database)
        self.inspector_tab.import_requested.connect(self._on_folder_import_requested)
        self.gallery_tab.open_image_requested.connect(self._on_open_image_requested)
        self.gallery_tab.walkthrough_requested.connect(
            self._on_walkthrough_requested
        )
        self.gallery_tab.batch_requested.connect(self._on_batch_requested)
        self.gallery_tab.delete_requested.connect(self._on_gallery_delete_requested)

        self.editing_panel.session_finished.connect(self._on_session_finished)
        self.editing_panel.batch_finished.connect(self._on_batch_finished)

        self.tabs.currentChanged.connect(self._on_tab_changed)

    # Start/database tab -> session start

    def _on_folder_import_requested(
        self, db: Database, folder: Path, recursive: bool, only: set | None = None
    ) -> None:
        started = self.editing_panel.start_session(db, folder, recursive, only)
        if not started:
            return
        self.gallery_tab.refresh(self.editing_panel.pairs)
        self.inspector_tab.set_import_enabled(False)
        self.start_tab.set_import_enabled(
            False, "Zuerst die aktuelle Sitzung abschließen oder beenden."
        )
        self.tabs.setCurrentIndex(_GALLERY_TAB)

    # Gallery tab -> editing panel

    def _on_open_image_requested(self, index: int) -> None:
        self.editing_panel.jump_to_index(index)
        self.tabs.setCurrentIndex(_EDIT_TAB)

    def _on_walkthrough_requested(self) -> None:
        self.editing_panel.start_walkthrough()
        self.tabs.setCurrentIndex(_EDIT_TAB)

    def _on_batch_requested(self, pairs: list[ImagePair]) -> None:
        self.editing_panel.start_batch(pairs)
        self.tabs.setCurrentIndex(_EDIT_TAB)

    def _on_gallery_delete_requested(self, pairs: list[ImagePair]) -> None:
        self.editing_panel.mark_pairs_deleted(pairs)
        self.gallery_tab.refresh(self.editing_panel.pairs)

    # Editing panel -> back to gallery / start

    def _on_batch_finished(self) -> None:
        self.gallery_tab.refresh(self.editing_panel.pairs)
        self.tabs.setCurrentIndex(_GALLERY_TAB)

    def _on_session_finished(self) -> None:
        self.gallery_tab.refresh(self.editing_panel.pairs)
        self.start_tab.set_import_enabled(True)
        self.inspector_tab.set_import_enabled(True)
        self.inspector_tab.invalidate()
        self.tabs.setCurrentIndex(_START_TAB)

    # Keep the gallery's badges in sync whenever it becomes visible
    # (e.g. after tagging a single image reached via double-click and
    # navigating back manually).

    def _on_tab_changed(self, index: int) -> None:
        if index == _GALLERY_TAB:
            self.gallery_tab.refresh(self.editing_panel.pairs)
        elif index == _DATABASE_TAB:
            self.inspector_tab.activate()

    # Lifecycle

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming convention)
        self.inspector_tab.shutdown()
        self.start_tab.close_database()
        super().closeEvent(event)
