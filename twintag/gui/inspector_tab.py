"""
Database tab ("Datenbank"): read-only inspection of the loaded database.

The folder containing the database file is the root. The view starts
with the root's folders only; images appear after entering a folder, or
as a flat result list once a search text or filter is set.

Filters live in a collapsible sidebar, one section per tag type plus the
file status. Values of one section are OR-ed, sections are AND-ed. Each
section only offers the values that occur among the images matching all
OTHER filters (e.g. after picking a Loktyp, only its Loknummern). Every entry
is looked up on disk (image_processing.locator), so missing and moved
files are visible. Double-click opens an image in the system's default
application. Exported photos are previewed and opened as their newest
export.

Images below the root that belong to no database entry can be listed
("Nicht erfasst") and handed to a tagging session (import_requested).

The tab writes two things, and never touches files: "Pfade reparieren"
stores where the files were found (relative to the root), after backing
up the database. "dieguten importieren" records which images in the
export folders belong to which entry. Renaming tags and re-tagging are
planned, not implemented.

Indexing the root and matching the entries runs on a worker thread,
thumbnails use gui.thumbnail_loader.ThumbnailLoader - each with a
progress bar. The database itself is only read on the GUI thread
(sqlite3 connections are bound to their thread).
"""

from __future__ import annotations

import re
import sqlite3
from html import escape
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyle,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from twintag.database.database import Database
from twintag.database.models import Photo
from twintag.gui.thumbnail_loader import ThumbnailLoader
from twintag.gui.theme import ACCENT, DANGER
from twintag.image_processing import locator
from twintag.image_processing.scanner import (
    EXPORT_FOLDER,
    JPG_EXTENSIONS,
    RAW_EXTENSIONS,
    SUPPORTED_EXTENSIONS,
)
from twintag.models.image_pair import ImagePair

_THUMBNAIL_SIZE = 160
_FILTER_PANEL_WIDTH = 250

# Filter section key of the file status (tag sections use the tag name)
_STATUS = None
# ... and of the export state (a NUL can't be part of a tag name)
_EXPORT = "\0export"

# Virtual folders shown at the root next to the real ones
_IN_ROOT = "in_root"
_OUTSIDE = "outside"
_MISSING = "missing"

_STATUS_COMPLETE = "Vorhanden"
_STATUS_MISSING = "Fehlt (ganz oder teilweise)"
_STATUS_MOVED = "Verschoben"
_STATUSES = (_STATUS_COMPLETE, _STATUS_MISSING, _STATUS_MOVED)

_EXPORTED = f"In {EXPORT_FOLDER}"
_NOT_EXPORTED = "Nicht exportiert"
# Sections with a fixed set and order of values
_FIXED_SECTIONS = {
    _EXPORT: ("Export", (_EXPORTED, _NOT_EXPORTED)),
    _STATUS: ("Status", _STATUSES),
}

# Sort modes; tag modes carry the tag name instead
_SORT_NAME = ("name", False)
_SORT_NAME_DESC = ("name", True)
_SORT_NEWEST = ("date", True)
_SORT_OLDEST = ("date", False)

_ENTRY_ROLE = Qt.UserRole
_FOLDER_ROLE = Qt.UserRole + 1


def _values(entry: locator.LocatedPhoto, key: Optional[str]) -> List[str]:
    """What an entry offers to the filter section `key`."""
    if key == _EXPORT:
        return [_EXPORTED if entry.exports else _NOT_EXPORTED]
    if key is not _STATUS:
        return [entry.tags[key]] if key in entry.tags else []
    states = [_STATUS_MISSING if entry.missing else _STATUS_COMPLETE]
    if entry.moved:
        states.append(_STATUS_MOVED)
    return states


def _natural(text: str) -> list:
    """Sort key that orders numbers by value ("9" before "016")."""
    return [
        int(part) if part.isdigit() else part
        for part in re.split(r"(\d+)", text.casefold())
    ]


def _find_uncatalogued(
    index: locator.FolderIndex, entries: List[locator.LocatedPhoto]
) -> List[locator.LocatedPhoto]:
    """
    Images no database entry points to, grouped into JPG/RAW pairs like
    scanner.scan_folder() does. Wrapped as entries (negative IDs, no
    tags) so they can be shown like all others.
    """
    known = {p for e in entries for p in (e.jpg_path, e.raw_path) if p}
    groups: Dict[Tuple[Path, str], Dict[str, Path]] = {}
    for paths in index.files.values():
        for path in paths:
            suffix = path.suffix.lower()
            if suffix in SUPPORTED_EXTENSIONS:
                kind = "jpg" if suffix in JPG_EXTENSIONS else "raw"
                groups.setdefault((path.parent, path.stem), {})[kind] = path

    result = []
    for (_parent, stem), files in sorted(groups.items()):
        if known.isdisjoint(files.values()):
            photo = Photo(
                -len(result) - 1, None, None, None, None, stem, None, None, None, ""
            )
            entry = locator.LocatedPhoto(
                photo, {}, files.get("jpg"), files.get("raw")
            )
            for image in files.values():
                entry.sidecars += [
                    p
                    for p in locator.find_sidecars(image, index)
                    if p not in entry.sidecars
                ]
            result.append(entry)
    return result


class _ScanSignals(QObject):
    # generation, number of files seen so far
    indexing = Signal(int, int)
    # generation, done, total
    matching = Signal(int, int, int)
    # generation, FolderIndex, list of LocatedPhoto
    finished = Signal(int, object, object)
    # generation, error message
    failed = Signal(int, str)


class _ScanTask(QRunnable):
    """Indexes the root folder and looks up every database entry."""

    def __init__(self, generation: int, root: Path, rows: list, signals: _ScanSignals):
        super().__init__()
        self._generation = generation
        self._root = root
        self._rows = rows  # (Photo, tag values, export paths)
        self._signals = signals
        self.cancelled = False

    def run(self) -> None:
        try:
            index = locator.index_folder(
                self._root,
                on_progress=lambda n: self._signals.indexing.emit(self._generation, n),
                cancelled=lambda: self.cancelled,
            )
            entries = []
            for done, (photo, tags, exports) in enumerate(self._rows, start=1):
                if self.cancelled:
                    return
                entries.append(locator.locate_photo(photo, tags, index, exports))
                if done % 50 == 0 or done == len(self._rows):
                    self._signals.matching.emit(self._generation, done, len(self._rows))
            self._signals.finished.emit(self._generation, index, entries)
        except OSError as exc:
            self._signals.failed.emit(self._generation, str(exc))


class InspectorTab(QWidget):
    """Browse, search and filter the loaded database - see module docstring."""

    # Database, folder, include subfolders, set of files to tag
    import_requested = Signal(Database, Path, bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._db: Optional[Database] = None
        self._root: Optional[Path] = None
        self._folder: Optional[Path] = None
        self._virtual_folder: Optional[str] = None
        self._index: Optional[locator.FolderIndex] = None
        self._entries: List[locator.LocatedPhoto] = []
        self._loaded_changes: Optional[int] = None
        self._uncatalogued: List[locator.LocatedPhoto] = []
        self._import_enabled = True
        self._repairs: dict = {}

        self._scan_pool = QThreadPool(self)
        self._scan_pool.setMaxThreadCount(1)
        self._scan_task: Optional[_ScanTask] = None
        self._scan_generation = 0
        self._scan_signals = _ScanSignals()
        self._scan_signals.indexing.connect(self._on_indexing)
        self._scan_signals.matching.connect(self._on_matching)
        self._scan_signals.finished.connect(self._on_scan_finished)
        self._scan_signals.failed.connect(self._on_scan_failed)

        # Per scan: ImagePairs and thumbnails, keyed by photo ID
        self._pairs: Dict[int, ImagePair] = {}
        self._thumbnails: Dict[int, QPixmap] = {}
        self._items: Dict[int, QListWidgetItem] = {}
        self._pending: Dict[int, int] = {}  # id(pair) -> photo ID
        self._requested = 0
        self._loader: Optional[ThumbnailLoader] = None
        # Filter state by section key (see _STATUS)
        self._sections: List[Optional[str]] = []
        self._selected: Dict[Optional[str], Set[str]] = {}
        self._expanded: Set[Optional[str]] = set()
        self._chips: List[Tuple[Optional[str], str]] = []

        placeholder = QPixmap(_THUMBNAIL_SIZE, _THUMBNAIL_SIZE)
        placeholder.fill(QColor("#232329"))
        self._placeholder_icon = QIcon(placeholder)

        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        heading_row = QHBoxLayout()
        heading = QLabel("Datenbank")
        heading.setObjectName("heading")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        self.repair_button = QPushButton()
        self.repair_button.setVisible(False)
        self.repair_button.clicked.connect(self._repair_paths)
        heading_row.addWidget(self.repair_button)
        self.export_import_button = QPushButton(f"{EXPORT_FOLDER} importieren")
        self.export_import_button.setVisible(False)
        self.export_import_button.clicked.connect(self._import_exports)
        heading_row.addWidget(self.export_import_button)
        self.reload_button = QPushButton("Neu prüfen")
        self.reload_button.setToolTip("Ordner erneut nach den Bildern durchsuchen.")
        self.reload_button.setEnabled(False)
        self.reload_button.clicked.connect(self.reload)
        heading_row.addWidget(self.reload_button)
        layout.addLayout(heading_row)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Suchen (Dateiname oder Tag-Wert)...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _text: self._show())
        search_row.addWidget(self.search_edit, stretch=1)
        self.sort_box = QComboBox()
        self.sort_box.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.sort_box.currentIndexChanged.connect(lambda _i: self._show())
        self._fill_sort_box([])
        search_row.addWidget(self.sort_box)
        self.filter_button = QPushButton("Filter")
        self.filter_button.setCheckable(True)
        self.filter_button.setChecked(True)
        self.filter_button.toggled.connect(
            lambda shown: self.filter_panel.setVisible(shown)
        )
        search_row.addWidget(self.filter_button)
        layout.addLayout(search_row)

        # Active filters, each removable by clicking it
        self.chip_label = QLabel()
        self.chip_label.setWordWrap(True)
        self.chip_label.setVisible(False)
        self.chip_label.linkActivated.connect(self._on_chip_clicked)
        layout.addWidget(self.chip_label)

        path_row = QHBoxLayout()
        self.up_button = QPushButton("Zurück")
        self.up_button.setEnabled(False)
        self.up_button.clicked.connect(self._go_up)
        path_row.addWidget(self.up_button)
        self.path_label = QLabel()
        self.path_label.setObjectName("rowLabel")
        path_row.addWidget(self.path_label, stretch=1)
        self.uncatalogued_button = QPushButton()
        self.uncatalogued_button.setCheckable(True)
        self.uncatalogued_button.setToolTip(
            "Bilder in diesem Ordner (inkl. Unterordner) anzeigen, die in "
            "keinem Datenbankeintrag stehen."
        )
        self.uncatalogued_button.setVisible(False)
        self.uncatalogued_button.toggled.connect(lambda _on: self._show())
        path_row.addWidget(self.uncatalogued_button)
        self.import_button = QPushButton()
        self.import_button.setObjectName("primaryButton")
        self.import_button.setVisible(False)
        self.import_button.clicked.connect(self._request_import)
        path_row.addWidget(self.import_button)
        layout.addLayout(path_row)

        self.status_label = QLabel("Keine Datenbank ausgewählt.")
        self.status_label.setObjectName("subtleLabel")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.list_widget = QListWidget()
        self.list_widget.setViewMode(QListWidget.IconMode)
        self.list_widget.setIconSize(QSize(_THUMBNAIL_SIZE, _THUMBNAIL_SIZE))
        self.list_widget.setGridSize(QSize(_THUMBNAIL_SIZE + 24, _THUMBNAIL_SIZE + 60))
        self.list_widget.setResizeMode(QListWidget.Adjust)
        self.list_widget.setMovement(QListWidget.Static)
        self.list_widget.setWordWrap(True)
        self.list_widget.itemActivated.connect(self._on_item_activated)
        self.list_widget.currentItemChanged.connect(self._on_current_item_changed)
        self.list_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)

        self.filter_panel = QWidget()
        self.filter_panel.setFixedWidth(_FILTER_PANEL_WIDTH)
        panel_layout = QVBoxLayout(self.filter_panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        self.value_search = QLineEdit()
        self.value_search.setPlaceholderText("Filterwert suchen...")
        self.value_search.setClearButtonEnabled(True)
        self.value_search.textChanged.connect(lambda _text: self._build_filter_tree())
        panel_layout.addWidget(self.value_search)
        self.filter_tree = QTreeWidget()
        self.filter_tree.setHeaderHidden(True)
        self.filter_tree.setIndentation(14)
        self.filter_tree.itemChanged.connect(self._on_filter_changed)
        self.filter_tree.itemClicked.connect(self._on_filter_clicked)
        self.filter_tree.itemExpanded.connect(
            lambda item: self._expanded.add(item.data(0, _ENTRY_ROLE))
        )
        self.filter_tree.itemCollapsed.connect(
            lambda item: self._expanded.discard(item.data(0, _ENTRY_ROLE))
        )
        panel_layout.addWidget(self.filter_tree)

        content_row = QHBoxLayout()
        content_row.addWidget(self.filter_panel)
        content_row.addWidget(self.list_widget, stretch=1)
        layout.addLayout(content_row, stretch=1)

        self.detail_label = QLabel()
        self.detail_label.setObjectName("subtleLabel")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.PlainText)
        layout.addWidget(self.detail_label)

    # Public API

    def set_database(self, db: Database, db_path: Path) -> None:
        """Switches to another database; loading starts in activate()."""
        self._cancel_scan()
        self._db = db
        self._root = Path(db_path).resolve().parent
        self._loaded_changes = None
        self._folder = self._root
        self._virtual_folder = None
        self.search_edit.clear()
        self.value_search.clear()
        self._selected = {}
        self._expanded = set()
        self.uncatalogued_button.setChecked(False)
        self.sort_box.setCurrentIndex(0)
        self.reload_button.setEnabled(True)
        self._reset_results()

    def activate(self) -> None:
        """Called when the tab becomes visible: (re)loads if outdated."""
        if self._db is not None and self._db.change_count != self._loaded_changes:
            self.reload()

    def invalidate(self) -> None:
        """Files may have changed: rescan when the tab is next shown."""
        self._loaded_changes = None

    def set_import_enabled(self, enabled: bool) -> None:
        """Only one tagging session can be active at a time."""
        self._import_enabled = enabled
        hint = "" if enabled else "Zuerst die aktuelle Sitzung abschließen oder beenden."
        for button in (
            self.import_button,
            self.repair_button,
            self.export_import_button,
        ):
            button.setEnabled(enabled)
            button.setToolTip(hint)

    def shutdown(self) -> None:
        """Stops background work before the application closes."""
        self._cancel_scan()
        self._scan_pool.waitForDone()
        if self._loader is not None:
            self._loader.cancel_pending()

    # Loading

    def reload(self) -> None:
        if self._db is None:
            return
        self._cancel_scan()
        self._reset_results()
        self._loaded_changes = self._db.change_count

        tags = self._db.get_all_photo_tags()
        exports = self._db.get_all_exports()
        rows = [
            (p, tags.get(p.id, {}), exports.get(p.id, []))
            for p in self._db.get_all_photos()
        ]
        tag_names = [t.name for t in self._db.get_tag_definitions()]
        self._sections = [*tag_names, _EXPORT, _STATUS]
        self._fill_sort_box(tag_names)

        self.status_label.setText("Ordner wird durchsucht...")
        self.progress_bar.setRange(0, 0)  # total unknown while walking
        self.progress_bar.setVisible(True)
        self._scan_task = _ScanTask(
            self._scan_generation, self._root, rows, self._scan_signals
        )
        self._scan_pool.start(self._scan_task)

    def _cancel_scan(self) -> None:
        self._scan_generation += 1
        if self._scan_task is not None:
            self._scan_task.cancelled = True
            self._scan_task = None

    def _reset_results(self) -> None:
        if self._loader is not None:
            # A new loader per scan, so late results for the old
            # ImagePairs can't be mistaken for new ones.
            self._loader.thumbnail_ready.disconnect(self._on_thumbnail_ready)
            self._loader.cancel_pending()
            self._loader = None
        self._index = None
        self._entries = []
        self._uncatalogued = []
        self._repairs = {}
        self.repair_button.setVisible(False)
        self.export_import_button.setVisible(False)
        self.uncatalogued_button.setVisible(False)
        self.import_button.setVisible(False)
        self._pairs = {}
        self._thumbnails = {}
        self._items = {}
        self._pending = {}
        self._requested = 0
        self.list_widget.clear()
        self.filter_tree.clear()
        self.detail_label.clear()
        self.path_label.clear()
        self.up_button.setEnabled(False)
        self.progress_bar.setVisible(False)

    def _on_indexing(self, generation: int, count: int) -> None:
        if generation == self._scan_generation:
            self.status_label.setText(f"Ordner wird durchsucht... {count} Dateien")

    def _on_matching(self, generation: int, done: int, total: int) -> None:
        if generation != self._scan_generation:
            return
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(done)
        self.progress_bar.setFormat("Bilder werden geprüft... %v/%m")

    def _on_scan_failed(self, generation: int, message: str) -> None:
        if generation != self._scan_generation:
            return
        self.progress_bar.setVisible(False)
        self.status_label.setText(f"Ordner konnte nicht durchsucht werden: {message}")

    def _on_scan_finished(self, generation: int, index, entries) -> None:
        if generation != self._scan_generation:
            return
        self._scan_task = None
        self._index = index
        self._entries = entries
        self._uncatalogued = _find_uncatalogued(index, entries)
        self._repairs = locator.find_repairs(entries, self._db.stored_path)
        self.repair_button.setText(f"Pfade reparieren ({len(self._repairs)})")
        self.repair_button.setVisible(bool(self._repairs))
        self.export_import_button.setVisible(True)
        self._loader = ThumbnailLoader(self)
        self._loader.thumbnail_ready.connect(self._on_thumbnail_ready)
        if self._folder != self._root and self._folder not in index.folders:
            self._folder = self._root
        self.progress_bar.setVisible(False)
        self._show()

    # Repair

    def _repair_paths(self) -> None:
        """Writes the found locations to the database, after a backup."""
        moved = sum(e.moved for e in self._entries if e.photo.id in self._repairs)
        ambiguous = sum(bool(e.ambiguous) for e in self._entries)
        missing = sum(bool(e.missing) for e in self._entries)
        text = (
            f"Bei {len(self._repairs)} Einträgen wird der gespeicherte Pfad "
            f"ersetzt ({moved} verschoben, {len(self._repairs) - moved} nur "
            f"umgestellt, z.B. von absolut auf relativ).\n\n"
            "Pfade unterhalb des Datenbankordners werden relativ gespeichert. "
            "Bilddateien werden nicht verändert, und vorher wird eine Kopie "
            "der Datenbank angelegt."
        )
        if ambiguous:
            text += (
                f"\n\n{ambiguous} Einträge sind nicht eindeutig (mehrere "
                "Dateien mit demselben Namen) und bleiben unverändert."
            )
        if missing:
            text += f"\n\n{missing} Einträge mit fehlenden Dateien."
        answer = QMessageBox.question(
            self,
            "Pfade reparieren",
            text,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        try:
            backup = self._db.backup()
            self._db.update_current_paths(self._repairs)
        except (OSError, sqlite3.Error) as exc:
            QMessageBox.critical(
                self, "Pfade reparieren", f"Nichts geändert:\n{exc}"
            )
            return
        QMessageBox.information(
            self,
            "Pfade reparieren",
            f"{len(self._repairs)} Einträge aktualisiert.\n\nSicherung: {backup}",
        )
        self.reload()

    # Exports

    def _import_exports(self) -> None:
        """Records which images of the export folders belong to which entry."""
        title = f"{EXPORT_FOLDER} importieren"
        if not self._index.has_export_folder:
            QMessageBox.information(
                self,
                title,
                f'Kein Ordner "{EXPORT_FOLDER}" unterhalb von {self._root} gefunden.',
            )
            return

        matched, unmatched = locator.match_exports(
            self._index.exports, [e.photo for e in self._entries]
        )
        recorded = {
            path: photo_id
            for photo_id, paths in self._db.get_all_exports().items()
            for path in paths
        }
        added = [
            (photo_id, stored)
            for photo_id, path in matched
            for stored in [self._db.stored_path(str(path))]
            if recorded.get(stored) != photo_id
        ]
        # Records of exports that were deleted or moved in the meantime
        removed = [p for p in recorded if not (self._root / p).is_file()]
        try:
            self._db.update_exports(added, removed)
        except sqlite3.Error as exc:
            QMessageBox.critical(self, title, f"Nichts geändert:\n{exc}")
            return

        text = (
            f"{len(added)} Exporte neu zugeordnet, "
            f"{len(matched) - len(added)} waren schon erfasst."
        )
        if removed:
            text += f"\n{len(removed)} Einträge ohne Datei entfernt."
        if unmatched:
            names = "\n".join(sorted(p.name for p in unmatched)[:10])
            if len(unmatched) > 10:
                names += "\n..."
            text += (
                f"\n\n{len(unmatched)} ohne Original in der Datenbank, "
                f"nicht importiert:\n{names}"
            )
        QMessageBox.information(self, title, text)
        if added or removed:
            self.reload()

    # Filters

    def _is_filtering(self) -> bool:
        return bool(self.search_edit.text().strip()) or any(self._selected.values())

    def _matches(self, entry: locator.LocatedPhoto, skip=False) -> bool:
        """`skip` leaves one section out (False: apply all of them)."""
        for key, wanted in self._selected.items():
            if key != skip and wanted and wanted.isdisjoint(_values(entry, key)):
                return False

        return self._matches_text(entry)

    def _matches_text(self, entry: locator.LocatedPhoto) -> bool:
        photo = entry.photo
        text = " ".join(
            filter(
                None,
                [
                    photo.new_filename,
                    photo.original_jpg_name,
                    photo.original_raw_name,
                    *entry.tags.values(),
                ],
            )
        ).casefold()
        return all(word in text for word in self.search_edit.text().casefold().split())

    def _build_filter_tree(self) -> None:
        """Rebuilds sections, values and counts for the current folder."""
        if self._index is None:
            return
        scope = self._scope()
        needle = self.value_search.text().strip().casefold()
        scroll = self.filter_tree.verticalScrollBar().value()
        self.filter_tree.blockSignals(True)
        self.filter_tree.clear()

        for key in self._sections:
            counts: Dict[str, int] = {}
            for entry in scope:
                if self._matches(entry, skip=key):
                    for value in _values(entry, key):
                        counts[value] = counts.get(value, 0) + 1
            selected = self._selected.get(key, set())
            # A selected value stays listed so it can be unchecked.
            for value in selected:
                counts.setdefault(value, 0)

            title, order = _FIXED_SECTIONS.get(key, (key, None))
            values = (
                [v for v in order if v in counts]
                if order
                else sorted(counts, key=str.casefold)
            )
            values = [v for v in values if needle in v.casefold()]
            if not values:
                continue

            if selected:
                title += f" ({len(selected)})"
            section = QTreeWidgetItem(self.filter_tree, [title])
            section.setData(0, _ENTRY_ROLE, key)
            for value in values:
                item = QTreeWidgetItem(section, [f"{value}  ({counts[value]})"])
                item.setData(0, _ENTRY_ROLE, key)
                item.setData(0, _FOLDER_ROLE, value)
                item.setToolTip(0, value)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(0, Qt.Checked if value in selected else Qt.Unchecked)
            # While searching for a value, show all hits.
            section.setExpanded(bool(needle) or key in self._expanded)

        self.filter_tree.blockSignals(False)
        self.filter_tree.verticalScrollBar().setValue(scroll)

    def _update_chips(self) -> None:
        self._chips = [
            (key, value)
            for key in self._sections
            for value in sorted(self._selected.get(key, ()), key=str.casefold)
        ]
        links = [
            f'<a href="{i}" style="color: {ACCENT}; text-decoration: none;">'
            f'{escape(_FIXED_SECTIONS.get(key, (key,))[0])}: {escape(value)} ✕</a>'
            for i, (key, value) in enumerate(self._chips)
        ]
        if links:
            links.append(
                f'<a href="all" style="color: {DANGER};">Alle zurücksetzen</a>'
            )
        self.chip_label.setText("&nbsp;&nbsp;&nbsp; ".join(links))
        self.chip_label.setVisible(bool(links))
        count = len(self._chips)
        self.filter_button.setText(f"Filter ({count})" if count else "Filter")

    def _on_filter_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        selected = self._selected.setdefault(item.data(0, _ENTRY_ROLE), set())
        value = item.data(0, _FOLDER_ROLE)
        if item.checkState(0) == Qt.Checked:
            selected.add(value)
        else:
            selected.discard(value)
        # Deferred: _show() rebuilds the tree this item belongs to.
        QTimer.singleShot(0, self._show)

    def _on_filter_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if item.parent() is None:
            item.setExpanded(not item.isExpanded())

    def _on_chip_clicked(self, link: str) -> None:
        if link == "all":
            self._selected = {}
        else:
            key, value = self._chips[int(link)]
            self._selected[key].discard(value)
        QTimer.singleShot(0, self._show)

    # View

    def _is_outside(self, entry: locator.LocatedPhoto) -> bool:
        return entry.path is not None and not entry.path.is_relative_to(self._root)

    def _scope(self) -> List[locator.LocatedPhoto]:
        """Entries of the current folder, including its subfolders."""
        if self._virtual_folder == _IN_ROOT:
            return [e for e in self._entries if e.path and e.path.parent == self._root]
        if self._virtual_folder == _OUTSIDE:
            return [e for e in self._entries if self._is_outside(e)]
        if self._virtual_folder == _MISSING:
            return [e for e in self._entries if e.path is None]
        if self._folder == self._root:
            return self._entries
        return [
            e for e in self._entries if e.path and e.path.is_relative_to(self._folder)
        ]

    def _show(self) -> None:
        """Rebuilds the tiles for the current folder and filters."""
        if self._index is None:
            return
        # Drop queued thumbnails of the previous view first.
        self._loader.cancel_pending()
        self._pending = {}
        self._items = {}
        self.list_widget.clear()
        self.detail_label.clear()

        at_root = self._folder == self._root and self._virtual_folder is None
        new = self._uncatalogued_scope()
        if not new:
            self.uncatalogued_button.blockSignals(True)
            self.uncatalogued_button.setChecked(False)
            self.uncatalogued_button.blockSignals(False)
        show_new = self.uncatalogued_button.isChecked()
        self.uncatalogued_button.setVisible(bool(new))
        self.uncatalogued_button.setText(f"Nicht erfasst ({len(new)})")
        self.import_button.setVisible(show_new)
        self.import_button.setText(f"{len(new)} importieren && taggen")

        self.up_button.setEnabled(show_new or not at_root)
        self.path_label.setText(self._location_text())
        self._build_filter_tree()
        self._update_chips()
        # Tag and status filters don't apply to images without an entry.
        self.filter_button.setEnabled(not show_new)
        self.filter_panel.setVisible(not show_new and self.filter_button.isChecked())
        if show_new:
            self.chip_label.setVisible(False)

        scope = self._scope()
        if show_new:
            images = [e for e in new if self._matches_text(e)]
            summary = f"{len(images)} nicht erfasste Bilder"
        elif self._is_filtering():
            images = [e for e in scope if self._matches(e)]
            summary = f"{len(images)} Treffer"
        else:
            if self._virtual_folder is not None:
                images = scope
            else:
                self._add_folder_tiles()
                # The root shows folders only.
                images = (
                    []
                    if at_root
                    else [e for e in scope if e.path.parent == self._folder]
                )
            summary = f"{len(scope)} Bilder in der Datenbank"

        counted = images if self._is_filtering() else scope
        missing = sum(1 for e in counted if e.missing)
        moved = sum(1 for e in counted if e.moved)
        if not show_new:
            summary += f" - {missing} mit fehlenden Dateien, {moved} verschoben."
        self.status_label.setText(summary)

        for entry in self._sorted(images):
            self._add_image_tile(entry)
        self._requested = len(self._pending)
        self._update_progress()

    def _fill_sort_box(self, tag_names: List[str]) -> None:
        previous = self.sort_box.currentText()
        self.sort_box.blockSignals(True)
        self.sort_box.clear()
        for label, mode in (
            ("Name (A–Z)", _SORT_NAME),
            ("Name (Z–A)", _SORT_NAME_DESC),
            ("Neueste zuerst", _SORT_NEWEST),
            ("Älteste zuerst", _SORT_OLDEST),
        ):
            self.sort_box.addItem(label, mode)
        for name in tag_names:
            self.sort_box.addItem(f"Nach {name}", ("tag", name))
        self.sort_box.setCurrentIndex(max(0, self.sort_box.findText(previous)))
        self.sort_box.blockSignals(False)

    def _sorted(
        self, entries: List[locator.LocatedPhoto]
    ) -> List[locator.LocatedPhoto]:
        """Entries lacking the sort value come last, ordered by name."""
        kind, argument = self.sort_box.currentData()
        by_name = sorted(entries, key=lambda e: _natural(e.photo.new_filename))
        if kind == "name":
            return by_name[::-1] if argument else by_name
        if kind == "date":
            value = lambda e: e.photo.capture_datetime
            key, reverse = value, argument
        else:
            value = lambda e: e.tags.get(argument)
            key, reverse = lambda e: _natural(value(e)), False
        with_value = sorted((e for e in by_name if value(e)), key=key, reverse=reverse)
        return with_value + [e for e in by_name if not value(e)]

    def _uncatalogued_scope(self) -> List[locator.LocatedPhoto]:
        """Uncatalogued images of the current folder and its subfolders."""
        if self._virtual_folder == _IN_ROOT:
            return [e for e in self._uncatalogued if e.path.parent == self._root]
        if self._virtual_folder is not None:
            return []
        return [e for e in self._uncatalogued if e.path.is_relative_to(self._folder)]

    def _request_import(self) -> None:
        files = {
            path
            for e in self._uncatalogued_scope()
            for path in (e.jpg_path, e.raw_path)
            if path
        }
        recursive = self._virtual_folder is None
        folder = self._folder if recursive else self._root
        self.import_requested.emit(self._db, folder, recursive, files)

    def _location_text(self) -> str:
        virtual = {
            _IN_ROOT: "Bilder im Hauptordner",
            _OUTSIDE: "Außerhalb des Hauptordners",
            _MISSING: "Fehlende Bilder",
        }
        if self._virtual_folder is not None:
            return virtual[self._virtual_folder]
        if self._folder == self._root:
            return str(self._root)
        return str(self._folder.relative_to(self._root))

    def _add_folder_tiles(self) -> None:
        counts: Dict[Path, int] = {}
        for entry in self._entries:
            if entry.path is None or self._is_outside(entry):
                continue
            for parent in entry.path.parents:
                counts[parent] = counts.get(parent, 0) + 1
                if parent == self._root:
                    break

        folder_icon = self.style().standardIcon(QStyle.SP_DirIcon)
        for folder in self._index.folders:
            if folder.parent == self._folder:
                label = f"{folder.name}\n{counts.get(folder, 0)} Bilder"
                new = sum(e.path.is_relative_to(folder) for e in self._uncatalogued)
                if new:
                    label += f"\n{new} nicht erfasst"
                self._add_tile(folder_icon, label, folder)

        if self._folder != self._root:
            return
        for key, label, count in (
            (
                _IN_ROOT,
                "Im Hauptordner",
                sum(1 for e in self._entries if e.path and e.path.parent == self._root),
            ),
            (_OUTSIDE, "Außerhalb", sum(map(self._is_outside, self._entries))),
            (_MISSING, "Fehlend", sum(1 for e in self._entries if e.path is None)),
        ):
            if count:
                self._add_tile(folder_icon, f"{label}\n{count} Bilder", key)

    def _add_tile(self, icon: QIcon, text: str, target) -> None:
        item = QListWidgetItem(icon, text)
        item.setData(_FOLDER_ROLE, target)
        self.list_widget.addItem(item)

    def _add_image_tile(self, entry: locator.LocatedPhoto) -> None:
        photo_id = entry.photo.id
        text = entry.photo.new_filename
        if entry.path is None:
            text += "\n(fehlt)"
        elif entry.missing:
            text += "\n(unvollständig)"
        elif entry.moved:
            text += "\n(verschoben)"
        if entry.exports:
            text += "\n(exportiert)"

        item = QListWidgetItem(self._placeholder_icon, text)
        item.setData(_ENTRY_ROLE, entry)
        item.setToolTip(self._describe(entry))
        if entry.missing:
            item.setForeground(QColor(DANGER))
        self.list_widget.addItem(item)

        if entry.shown_path is None:
            item.setIcon(self.style().standardIcon(QStyle.SP_MessageBoxWarning))
            return
        self._items[photo_id] = item
        if photo_id in self._thumbnails:
            self._set_thumbnail(item, self._thumbnails[photo_id])
            return
        pair = self._pairs.setdefault(
            photo_id,
            ImagePair(
                stem=entry.shown_path.stem,
                # An export (any image format) is loaded like a JPG
                jpg_path=entry.exports[-1] if entry.exports else entry.jpg_path,
                raw_path=entry.raw_path,
            ),
        )
        self._pending[id(pair)] = photo_id
        self._loader.submit(pair, round(_THUMBNAIL_SIZE * self.devicePixelRatioF()))

    def _describe(self, entry: locator.LocatedPhoto) -> str:
        tags = ", ".join(f"{k}: {v}" for k, v in entry.tags.items()) or "Keine Tags"
        lines = [tags if entry.photo.id > 0 else "Nicht in der Datenbank erfasst"]
        lines += [str(p) for p in (entry.jpg_path, entry.raw_path) if p is not None]
        if entry.missing:
            lines.append("Fehlt: " + ", ".join(entry.missing))
        if entry.ambiguous:
            lines.append("Mehrere Kopien gefunden - wird nicht automatisch repariert.")
        for label, paths in (
            ("Bearbeitungsdatei", entry.sidecars),
            ("Export", entry.exports),
        ):
            lines += [f"{label}: {p.name}" for p in paths]
        return "\n".join(lines)

    # Thumbnails

    def _set_thumbnail(self, item: QListWidgetItem, pixmap: QPixmap) -> None:
        if not pixmap.isNull():
            item.setIcon(QIcon(pixmap))

    def _on_thumbnail_ready(self, pair_id: int, thumbnail: Optional[QImage]) -> None:
        photo_id = self._pending.pop(pair_id, None)
        if photo_id is None:
            return  # belongs to a view that is no longer shown
        pixmap = QPixmap.fromImage(thumbnail) if thumbnail is not None else QPixmap()
        pixmap.setDevicePixelRatio(self.devicePixelRatioF())
        self._thumbnails[photo_id] = pixmap
        self._set_thumbnail(self._items[photo_id], pixmap)
        self._update_progress()

    def _update_progress(self) -> None:
        self.progress_bar.setVisible(bool(self._pending))
        if self._pending:
            self.progress_bar.setRange(0, self._requested)
            self.progress_bar.setValue(self._requested - len(self._pending))
            self.progress_bar.setFormat("Vorschaubilder werden geladen... %v/%m")

    # Interaction

    def _go_up(self) -> None:
        if self.uncatalogued_button.isChecked():
            self.uncatalogued_button.setChecked(False)  # triggers _show()
            return
        if self._virtual_folder is not None:
            self._virtual_folder = None
        elif self._folder != self._root:
            self._folder = self._folder.parent
        self._show()

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        target = item.data(_FOLDER_ROLE)
        if isinstance(target, Path):
            self._folder = target
        elif target is not None:
            self._virtual_folder = target
        else:
            entry = item.data(_ENTRY_ROLE)
            if entry.shown_path is not None:
                self._open(entry.shown_path)
            return
        # Deferred: rebuilding the list right here would delete the
        # activated item while Qt still uses it.
        QTimer.singleShot(0, self._show)

    def _on_current_item_changed(self, item, _previous) -> None:
        entry = item.data(_ENTRY_ROLE) if item is not None else None
        self.detail_label.setText(self._describe(entry) if entry is not None else "")

    def _show_context_menu(self, position) -> None:
        item = self.list_widget.itemAt(position)
        entry = item.data(_ENTRY_ROLE) if item is not None else None
        if entry is None or entry.shown_path is None:
            return
        menu = QMenu(self)
        for label, path in (
            ("JPG öffnen", entry.jpg_path),
            ("RAW öffnen", entry.raw_path),
            *((f"Export öffnen: {p.name}", p) for p in entry.exports),
            ("Ordner öffnen", entry.path.parent if entry.path else None),
        ):
            if path is not None:
                action = menu.addAction(label)
                action.triggered.connect(lambda _checked, p=path: self._open(p))
        menu.exec(self.list_widget.viewport().mapToGlobal(position))

    @staticmethod
    def _open(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
