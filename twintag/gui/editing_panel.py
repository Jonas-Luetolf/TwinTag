"""
Editing panel (EditingPanel): tagging UI for one folder's images.

Embedded as the "Bearbeiten" tab of gui.main_window.MainWindow. Unlike
the rest of the app's widgets, this one is long-lived: it is created
once and reused for every imported folder (one session at a time, see
gui.start_tab.StartTab) via start_session(), rather than being
recreated per folder.

Flow:
1. start_session(db, folder, recursive): scans the folder, shows an
   overview (OverviewDialog) and fills self.pairs. Does NOT show any
   image itself - the caller (MainWindow, after switching to the
   gallery tab) decides how editing actually starts:
   - jump_to_index(i): open one specific image directly (double-click
     on a tile in the gallery)
   - start_walkthrough(): continue the normal one-by-one flow from the
     first not-yet-edited image
   - start_batch(pairs): tag the first of several selected images,
     then copy its tags onto the rest (see save_and_next/_finish_batch)
2. Normal walkthrough: go through images one by one (ImageViewer),
   capture all defined tags or mark an image for deletion
3. On finish: check all required tags are filled in; ask once which
   optional tags should go into filenames; show a summary (SummaryDialog)
4. On confirmation: delete files, assign IDs, rename, update the DB -
   the session then resets (self.pairs cleared) and session_finished
   is emitted so MainWindow can switch back to the start tab.

No hardcoded image attributes (like the old "Loktyp"/"Loknummer") -
every attribute is a freely defined tag (see
database.models.TagDefinition), created via gui.create_db_dialog.
"""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Set

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twintag.database.database import Database
from twintag.database.models import Photo, TagDefinition
from twintag.gui.dialogs import (
    AlreadyFormattedDialog,
    OverviewDialog,
    ProgressDialog,
    SummaryDialog,
    TagFilenameDialog,
)
from twintag.gui.image_viewer import ImageViewer
from twintag.image_processing import renamer
from twintag.image_processing.exif_reader import exiftool_available
from twintag.image_processing.scanner import detect_existing_format, scan_folder
from twintag.models.image_pair import ImagePair


class EditingPanel(QWidget):
    """Tagging UI for one folder's images - see module docstring."""

    # Emitted once a (full or batch) tagging action is done and the
    # gallery tab should be shown/refreshed again.
    session_finished = Signal()
    batch_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.db: Optional[Database] = None
        self.folder: Optional[Path] = None
        self.recursive: bool = False

        self.pairs: List[ImagePair] = []
        self.current_index: int = 0
        # Undo stack: list of (pair_index, snapshot_before_the_action)
        self._undo_stack: List[tuple[int, dict]] = []

        # {date: highest already-assigned ID} - see start_session().
        self.date_offsets: dict = {}

        # Set while a "Batch benennen" action is in progress (see
        # start_batch/_finish_batch): the full list of pairs the
        # currently-shown pair's tags will be copied onto once saved.
        self.batch_pairs: Optional[List[ImagePair]] = None

        self.tag_definitions: List[TagDefinition] = []

        self._build_ui()
        self._setup_shortcuts()

    # UI setup

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        self.viewer = ImageViewer(self.tag_definitions)
        self.viewer.export_requested.connect(self.export_current)
        layout.addWidget(self.viewer, stretch=1)

        self.batch_info_label = QLabel("")
        self.batch_info_label.setObjectName("subtleLabel")
        self.batch_info_label.setWordWrap(True)
        self.batch_info_label.setVisible(False)
        layout.addWidget(self.batch_info_label)

        # Navigation/action buttons. These always work, regardless of
        # whether keyboard focus is in an input field (where arrow
        # keys would otherwise move the text cursor instead).
        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.prev_button = QPushButton("◀ Zurück")
        self.prev_button.clicked.connect(self.go_previous)
        button_row.addWidget(self.prev_button)

        self.save_next_button = QPushButton("Weiter ▶ (Enter)")
        self.save_next_button.setObjectName("primaryButton")
        self.save_next_button.clicked.connect(self.save_and_next)
        button_row.addWidget(self.save_next_button)

        self.delete_button = QPushButton("Löschen (Entf)")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.setToolTip("Zum Löschen markieren")
        self.delete_button.clicked.connect(self.mark_delete_current)
        button_row.addWidget(self.delete_button)

        self.undo_button = QPushButton("Rückgängig (Strg+Z)")
        self.undo_button.clicked.connect(self.undo)
        button_row.addWidget(self.undo_button)

        self.batch_cancel_button = QPushButton("Batch abbrechen")
        self.batch_cancel_button.setVisible(False)
        self.batch_cancel_button.clicked.connect(self._cancel_batch)
        button_row.addWidget(self.batch_cancel_button)

        layout.addLayout(button_row)

        # Second row: copy tags from the previous image (only enabled
        # when there is a previous image) and the two finish actions.
        button_row_2 = QHBoxLayout()
        button_row_2.setSpacing(10)

        self.copy_prev_button = QPushButton("Tags übernehmen")
        self.copy_prev_button.setToolTip(
            "Übernimmt die Tag-Werte des vorherigen Bildes 1:1, "
            "speichert direkt und wechselt zum nächsten Bild. Zum "
            "Löschen markierte Bilder werden dabei übersprungen - "
            "die Werte stammen vom letzten nicht markierten Bild davor."
        )
        self.copy_prev_button.clicked.connect(self.copy_tags_from_previous_and_next)
        button_row_2.addWidget(self.copy_prev_button)

        self.finish_button = QPushButton("Abschließen")
        self.finish_button.setToolTip("Bearbeitung abschließen")
        self.finish_button.clicked.connect(self.finish_editing)
        button_row_2.addWidget(self.finish_button)

        self.finish_processed_button = QPushButton("Früh abschließen")
        self.finish_processed_button.setToolTip(
            "Verarbeitet nur Bilder, die bereits getaggt oder zum Löschen "
            "markiert wurden. Noch unberührte Bilder (keine Tags gesetzt) "
            "bleiben unverändert im Ordner liegen."
        )
        self.finish_processed_button.clicked.connect(
            lambda: self.finish_editing(only_processed=True)
        )
        button_row_2.addWidget(self.finish_processed_button)

        layout.addLayout(button_row_2)

        status_row = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("subtleLabel")
        status_row.addWidget(self.status_label, stretch=1)
        self.position_label = QLabel("")
        self.position_label.setObjectName("subtleLabel")
        status_row.addWidget(self.position_label)
        layout.addLayout(status_row)

    def _setup_shortcuts(self) -> None:
        # WidgetWithChildrenShortcut: these shortcuts must only fire
        # while this panel (the "Bearbeiten" tab) actually has focus -
        # the default WindowShortcut context would make them active
        # for the whole MainWindow, including the Start/Übersicht
        # tabs, now that everything lives in one window.
        for key, handler in (
            (Qt.Key_Right, self.save_and_next),
            (Qt.Key_Left, self.go_previous),
            (Qt.Key_Return, self.save_and_next),
            (Qt.Key_Enter, self.save_and_next),
            (Qt.Key_Delete, self.mark_delete_current),
        ):
            shortcut = QShortcut(QKeySequence(key), self, activated=handler)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)

        undo_shortcut = QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo)
        undo_shortcut.setContext(Qt.WidgetWithChildrenShortcut)

    # Session lifecycle

    @property
    def has_active_session(self) -> bool:
        return bool(self.pairs)

    def start_session(
        self,
        db: Database,
        folder: Path,
        recursive: bool = False,
        only: Optional[Set[Path]] = None,
    ) -> bool:
        """
        Starts a new tagging session for `folder`: scans it, runs the
        overview/already-formatted dialogs, and fills self.pairs.

        Returns True if there is at least one pair to edit (the caller
        - gui.main_window.MainWindow - then switches to the gallery
        tab), False if the user cancelled or there was nothing to do.

        `only`, if given, restricts the session to these files (used to
        import just the images not yet in the database).

        Deliberately does NOT show any image - jump_to_index(),
        start_walkthrough() or start_batch() do that, depending on how
        the gallery tab is used afterwards.
        """
        self.db = db
        self.folder = Path(folder)
        self.recursive = recursive
        self.tag_definitions = self.db.get_tag_definitions()
        self.viewer.set_tag_definitions(self.tag_definitions)
        for tag_def in self.tag_definitions:
            self.viewer.set_tag_value_suggestions(
                tag_def.name, self.db.get_tag_value_suggestions(tag_def.id)
            )

        self.pairs = []
        self.current_index = 0
        self._undo_stack = []
        self.batch_pairs = None
        self.date_offsets = {}

        if not exiftool_available():
            QMessageBox.warning(
                self,
                "exiftool nicht gefunden",
                "Das Kommandozeilen-Tool 'exiftool' wurde nicht gefunden "
                "(nicht installiert oder nicht im PATH).\n\n"
                "Aufnahmezeiten können daher NICHT aus den EXIF-Daten der "
                "Fotos gelesen werden - stattdessen wird für ALLE Bilder "
                "das Dateisystem-Datum verwendet, was ungenau sein kann "
                "(z.B. beim Kopieren von einer Speicherkarte).\n\n"
                "Installation:\n"
                "  Linux: sudo apt install libimage-exiftool-perl\n"
                "  macOS: brew install exiftool\n"
                "  Windows: Installer von https://exiftool.org/ "
                "(Datei ggf. in 'exiftool.exe' umbenennen und in den "
                "PATH aufnehmen)\n\n"
                "Die Bearbeitung funktioniert trotzdem, nur eben ohne "
                "EXIF-Zeiten.",
            )

        if not self.tag_definitions:
            answer = QMessageBox.question(
                self,
                "Keine Tags definiert",
                "Es sind noch keine Tags definiert. Ohne Tags können "
                "Dateien nur nach Datum und laufender Nummer benannt "
                "werden.\n\n"
                "Tipp: Nutze im Startfenster \"Neue Datenbank erstellen...\", "
                "um Tags (z.B. Loktyp, Loknummer, Motiv, ...) festzulegen.\n\n"
                "Trotzdem ohne Tags fortfahren?",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return False

        if not self.db.is_below_root(self.folder):
            answer = QMessageBox.question(
                self,
                "Ordner außerhalb des Datenbankordners",
                f"Der Ordner liegt nicht unterhalb von {self.db.root}.\n\n"
                "Die Bilder werden deshalb mit absolutem Pfad gespeichert und "
                "im Tab \"Datenbank\" nicht mehr gefunden, wenn sie später "
                "verschoben werden.\n\nTrotzdem importieren?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return False

        try:
            scan_result = scan_folder(self.folder, recursive=self.recursive)
        except (NotADirectoryError, OSError) as exc:
            QMessageBox.critical(self, "Fehler beim Scannen", str(exc))
            return False

        if only is not None:
            scan_result.pairs = [
                p for p in scan_result.pairs if only.issuperset(p.all_paths)
            ]
            scan_result.jpg_count = sum(p.has_jpg for p in scan_result.pairs)
            scan_result.raw_count = sum(p.has_raw for p in scan_result.pairs)
            scan_result.unsupported_count = 0

        if scan_result.pair_count == 0:
            QMessageBox.information(
                self,
                "Keine Bilder gefunden",
                "Im angegebenen Ordner wurden keine gültigen JPG/RAW-Paare gefunden.",
            )
            return False

        dialog = OverviewDialog(scan_result, parent=self)
        if dialog.exec() != OverviewDialog.Accepted:
            return False

        all_pairs = scan_result.pairs
        already_formatted = scan_result.already_formatted_pairs

        skip_pairs: List[ImagePair] = []
        if already_formatted:
            already_dialog = AlreadyFormattedDialog(already_formatted, parent=self)
            # Importing uncatalogued files means tagging them, even if
            # they are already named in the target format.
            already_dialog.select_all_checkbox.setChecked(only is not None)
            already_dialog.exec()
            for pair in already_formatted:
                if not already_dialog.should_retag(pair):
                    skip_pairs.append(pair)

        # Skipped files are NOT included in editing (left untouched on
        # disk). Their existing ID is recorded per date as the start
        # value for new IDs.
        for pair in skip_pairs:
            if pair.existing_date is None or pair.existing_id is None:
                continue
            current_max = self.date_offsets.get(pair.existing_date, 0)
            self.date_offsets[pair.existing_date] = max(current_max, pair.existing_id)

        # IMPORTANT: also account for the highest ID already assigned
        # per capture day across the ENTIRE database - not just the
        # currently scanned folder. The database is global and knows
        # about every photo processed in past runs, even if since
        # moved or archived. Without this, new images from the same
        # capture day in a DIFFERENT import would start at ID 1 again
        # and collide with already-assigned IDs.
        db_offsets = self._compute_db_date_offsets()
        for date_key, id_value in db_offsets.items():
            self.date_offsets[date_key] = max(
                self.date_offsets.get(date_key, 0), id_value
            )

        skip_ids = {id(p) for p in skip_pairs}
        self.pairs = [p for p in all_pairs if id(p) not in skip_ids]

        if not self.pairs:
            QMessageBox.information(
                self,
                "Keine Bilder zu bearbeiten",
                "Alle gefundenen Bilder wurden übersprungen. Es gibt "
                "nichts mehr zu bearbeiten.",
            )
            return False

        for pair in self.pairs:
            pair.tag_values = {tag_def.name: "" for tag_def in self.tag_definitions}
        self.current_index = 0
        return True

    def _compute_db_date_offsets(self) -> dict:
        """
        Finds the highest ID already assigned per capture day by
        parsing the filename (new_filename) of every photo processed
        so far - regardless of which folder it was originally
        imported from, or whether it has since been moved/archived.
        """
        offsets: dict = {}
        for photo in self.db.get_all_photos():
            parsed = detect_existing_format(photo.new_filename)
            if parsed is None:
                continue
            date_key, id_value = parsed
            offsets[date_key] = max(offsets.get(date_key, 0), id_value)
        return offsets

    # Entry points used by the gallery tab

    def jump_to_index(self, index: int) -> None:
        """Jumps straight to the pair at `index` within the normal walkthrough."""
        if not self.pairs:
            return
        self.current_index = max(0, min(index, len(self.pairs) - 1))
        self._show_current()

    def start_walkthrough(self) -> None:
        """Jumps to the first not-yet-edited pair (or the first one if all are done)."""
        index = next((i for i, p in enumerate(self.pairs) if not p.edited), 0)
        self.jump_to_index(index)

    def start_batch(self, pairs: List[ImagePair]) -> None:
        """
        Starts batch tagging: shows the first of `pairs`, and once it
        is saved (see save_and_next/_finish_batch), copies its tags
        onto the rest of `pairs`.
        """
        if not pairs:
            return
        self.batch_pairs = list(pairs)
        first_pair = self.batch_pairs[0]
        index = next(i for i, p in enumerate(self.pairs) if p is first_pair)
        self._enter_batch_ui()
        self.jump_to_index(index)

    def mark_pairs_deleted(self, pairs: List[ImagePair], deleted: bool = True) -> None:
        """
        Marks every pair in `pairs` as marked_delete = `deleted` (each
        with its own undo entry) without navigating anywhere - used by
        GalleryTab's multi-select "Entf" shortcut, so several images
        can be marked for deletion directly from the tile overview
        without stepping through the per-image workflow.
        """
        for pair in pairs:
            if pair.marked_delete == deleted:
                continue
            index = next((i for i, p in enumerate(self.pairs) if p is pair), None)
            if index is None:
                continue
            self._undo_stack.append((index, pair.snapshot()))
            pair.marked_delete = deleted
            pair.edited = True

    # Navigation & display

    def _show_current(self) -> None:
        if not self.pairs:
            return
        pair = self.pairs[self.current_index]
        self.viewer.load_pair(pair)
        self.position_label.setText(
            f"Bild {self.current_index + 1} / {len(self.pairs)}"
        )
        if self.batch_pairs is None:
            self.prev_button.setEnabled(self.current_index > 0)
            self.copy_prev_button.setEnabled(self.current_index > 0)
        else:
            # load_pair() above unconditionally re-enables it - batch
            # mode must override that back to disabled (see
            # _enter_batch_ui).
            self.viewer.export_button.setEnabled(False)

    def save_and_next(self) -> None:
        """
        ENTER / right arrow / "Weiter" button: saves the
        current input for the shown image (with an undo entry) and
        moves to the next one. On the last image, asks whether to
        finish editing instead.

        In batch mode, saves the current (first) image's tags and
        copies them onto the rest of the batch instead (see
        _finish_batch) - there is no "next image" to move to.
        """
        if not self.pairs:
            return
        if self.batch_pairs is not None:
            self._finish_batch()
            return

        self._sync_fields_to_pair()
        self._refresh_all_tag_suggestions()

        if self.current_index >= len(self.pairs) - 1:
            self._show_status("Gespeichert.")
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self._show_status("Gespeichert.")

    def go_previous(self) -> None:
        if not self.pairs or self.batch_pairs is not None:
            return
        # Whatever is currently in the form is saved when leaving the
        # image too, so no typed input is lost.
        self._sync_fields_to_pair()
        if self.current_index <= 0:
            return
        self.current_index -= 1
        self._show_current()

    def _ask_finish_at_end(self) -> None:
        answer = QMessageBox.question(
            self,
            "Letztes Bild erreicht",
            "Du hast das letzte Bild erreicht. Bearbeitung jetzt abschließen?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.finish_editing()

    # Batch tagging

    def _enter_batch_ui(self) -> None:
        count = len(self.batch_pairs)
        self.batch_info_label.setText(
            f"Batch-Modus: Die Tags dieses Bildes werden nach dem Speichern "
            f"auf {count - 1} weitere ausgewählte Bild(er) übernommen."
        )
        self.batch_info_label.setVisible(True)
        self.save_next_button.setText(
            f"Auf {count} Bilder anwenden ▶"
        )
        self.prev_button.setEnabled(False)
        self.copy_prev_button.setEnabled(False)
        # Delete/Undo stay enabled on purpose - marking the currently
        # shown (first) batch image for deletion, or undoing that, is
        # still useful while batch-tagging is in progress (see
        # mark_delete_current()/undo() for the batch-mode handling).
        # Export is disabled though: it removes the exported pair from
        # self.pairs immediately, which would break batch_pairs' index
        # into self.pairs while a batch is in progress.
        self.viewer.export_button.setEnabled(False)
        self.finish_button.setEnabled(False)
        self.finish_processed_button.setEnabled(False)
        self.batch_cancel_button.setVisible(True)

    def _exit_batch_ui(self) -> None:
        self.batch_info_label.setVisible(False)
        self.save_next_button.setText("Weiter ▶ (Enter)")
        self.prev_button.setEnabled(self.current_index > 0)
        self.copy_prev_button.setEnabled(self.current_index > 0)
        self.viewer.export_button.setEnabled(True)
        self.finish_button.setEnabled(True)
        self.finish_processed_button.setEnabled(True)
        self.batch_cancel_button.setVisible(False)

    def _finish_batch(self) -> None:
        self._sync_fields_to_pair()
        first_pair = self.pairs[self.current_index]
        others = [p for p in self.batch_pairs if p is not first_pair]
        for pair in others:
            pair_index = next(i for i, p in enumerate(self.pairs) if p is pair)
            self._undo_stack.append((pair_index, pair.snapshot()))
            pair.tag_values = dict(first_pair.tag_values)
            pair.edited = True
        self._refresh_all_tag_suggestions()

        count = len(self.batch_pairs)
        self.batch_pairs = None
        self._exit_batch_ui()
        self._show_status(f"Tags auf {count} Bilder übernommen.", 2000)
        self.batch_finished.emit()

    def _cancel_batch(self) -> None:
        self.batch_pairs = None
        self._exit_batch_ui()
        self._show_status("Batch-Taggen abgebrochen.", 1500)
        self.batch_finished.emit()

    # Editing actions

    def _sync_fields_to_pair(self) -> None:
        """Copies the current form values into the shown pair (with an undo entry)."""
        if not self.pairs:
            return
        pair = self.pairs[self.current_index]
        tag_values = self.viewer.current_input()
        if tag_values == pair.tag_values:
            return  # nothing changed

        self._undo_stack.append((self.current_index, pair.snapshot()))

        pair.tag_values = tag_values
        pair.edited = True

    def _refresh_all_tag_suggestions(self) -> None:
        """
        Refreshes the autocomplete suggestions for every tag field.

        Combines values already stored in the database (past runs)
        with values entered for other images in the CURRENT session -
        so newly typed values become suggestions for the next images
        right away, even before anything is finally saved.
        """
        for tag_def in self.tag_definitions:
            values = set(self.db.get_tag_value_suggestions(tag_def.id))
            for pair in self.pairs:
                value = pair.tag_values.get(tag_def.name, "").strip()
                if value:
                    values.add(value)
            self.viewer.set_tag_value_suggestions(tag_def.name, sorted(values))

    def mark_delete_current(self) -> None:
        """
        DELETE / "Löschen" button: marks the current
        image for deletion (or unmarks it). Outside batch mode, moves
        straight to the next image - same as saving tags via
        "Weiter"; on the last image, asks whether to finish
        editing instead. In batch mode, only toggles the mark on the
        currently shown (first) batch image and stays put - there is
        no "next image" to move to while batch-tagging is in progress.
        """
        if not self.pairs:
            return
        pair = self.pairs[self.current_index]
        self._undo_stack.append((self.current_index, pair.snapshot()))
        pair.marked_delete = not pair.marked_delete
        pair.edited = True

        message = (
            "Zum Löschen markiert." if pair.marked_delete else "Löschmarkierung entfernt."
        )

        if self.batch_pairs is not None:
            self._show_current()
            self._show_status(message)
            return

        if self.current_index >= len(self.pairs) - 1:
            self._show_current()
            self._show_status(message)
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self._show_status(message)

    def export_current(self) -> None:
        """
        "Exportieren..." button (next to "Öffnen"):
        for images to keep but NOT rename/delete or add to the
        database - lets the user save the current pair somewhere else
        via a save dialog, then removes it from this session. For a
        JPG+RAW pair, both files move to the chosen directory under
        the same (possibly renamed) stem the user picked, so they stay
        paired at the new location.

        Not undoable (unlike mark_delete_current/undo) - it's a real
        filesystem move, not an in-memory change the undo stack could
        revert.
        """
        if not self.pairs or self.batch_pairs is not None:
            return
        pair = self.pairs[self.current_index]

        default_path = pair.jpg_path if pair.jpg_path is not None else pair.raw_path
        target_str, _filter = QFileDialog.getSaveFileName(
            self, "Bild exportieren...", str(default_path)
        )
        if not target_str:
            return  # dialog cancelled

        target_dir = Path(target_str).parent
        target_stem = Path(target_str).stem

        moves = []
        if pair.jpg_path is not None:
            moves.append((pair.jpg_path, target_dir / (target_stem + pair.jpg_path.suffix)))
        if pair.raw_path is not None:
            moves.append((pair.raw_path, target_dir / (target_stem + pair.raw_path.suffix)))

        # The save dialog already asked to overwrite `target_str` itself
        # if it existed - but for a pair, the SECOND (companion) target
        # path wasn't covered by that native prompt, so check it here.
        for source, destination in moves:
            if destination != Path(target_str) and destination.exists():
                overwrite = QMessageBox.question(
                    self,
                    "Datei existiert bereits",
                    f"'{destination.name}' existiert bereits am Zielort. "
                    f"Überschreiben?",
                )
                if overwrite != QMessageBox.Yes:
                    return  # abort entirely - nothing has been moved yet

        try:
            for source, destination in moves:
                shutil.move(str(source), str(destination))
        except OSError as exc:
            QMessageBox.critical(
                self, "Fehler beim Exportieren", f"Export fehlgeschlagen: {exc}"
            )
            return

        removed_index = self.current_index
        self.pairs.pop(removed_index)
        # Undo entries store a list index (see undo()) - removing a pair
        # shifts everything after it, and any entry for the removed
        # pair itself is now meaningless (that index holds a different
        # pair, or none). Without this, a later undo() could silently
        # restore the wrong image.
        self._undo_stack = [
            (index - 1 if index > removed_index else index, snapshot)
            for index, snapshot in self._undo_stack
            if index != removed_index
        ]

        if not self.pairs:
            self.current_index = 0
            self._show_status("Bild exportiert. Keine Bilder mehr in dieser Sitzung.")
            self.session_finished.emit()
            return

        self.current_index = min(self.current_index, len(self.pairs) - 1)
        self._show_current()
        self._show_status("Bild exportiert und aus dieser Sitzung entfernt.")

    def _previous_kept_index(self) -> int:
        """
        Index of the last image before `current_index` that is NOT
        marked for deletion. -1 if there is none. Images marked for
        deletion are skipped since their tags would be discarded anyway.
        """
        for i in range(self.current_index - 1, -1, -1):
            if not self.pairs[i].marked_delete:
                return i
        return -1

    def copy_tags_from_previous_and_next(self) -> None:
        """
        "Tags übernehmen" button: copies
        the previous image's tag values 1:1 into the currently shown
        image, saves it (with an undo entry), and moves to the next
        image - same as "Weiter". The "previous image" is
        the last one before this that isn't marked for deletion;
        marked images are skipped. Does nothing if there is none.
        """
        if not self.pairs or self.batch_pairs is not None or self.current_index <= 0:
            return

        previous_index = self._previous_kept_index()
        if previous_index < 0:
            self._show_status(
                "Kein vorheriges (nicht zum Löschen markiertes) Bild vorhanden.",
                2000,
            )
            return

        previous_pair = self.pairs[previous_index]
        pair = self.pairs[self.current_index]

        self._undo_stack.append((self.current_index, pair.snapshot()))
        pair.tag_values = dict(previous_pair.tag_values)
        pair.edited = True

        self._refresh_all_tag_suggestions()

        if self.current_index >= len(self.pairs) - 1:
            # We don't navigate away (last image) - the viewer would
            # otherwise still show the old (empty) form fields. If
            # finish_editing() ran now, it would read those stale
            # values and overwrite the tags just copied. So refresh
            # the viewer explicitly here.
            self._show_current()
            self._show_status("Tags übernommen und gespeichert.")
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self._show_status("Tags übernommen und gespeichert.")

    def undo(self) -> None:
        """
        CTRL+Z: undoes the last action. Works during batch mode too
        (e.g. to undo a delete-mark set on the currently shown batch
        image, see mark_delete_current) - every undo entry pushed
        while batch-tagging is in progress targets the same
        current_index, so this never navigates away from it.
        """
        if not self._undo_stack:
            self._show_status("Nichts rückgängig zu machen.")
            return
        index, snapshot = self._undo_stack.pop()
        self.pairs[index].restore(snapshot)
        self.current_index = index
        self._show_current()
        self._show_status("Letzte Aktion rückgängig gemacht.")

    # Status line (replaces QMainWindow.statusBar(), not available on a QWidget)

    def _show_status(self, message: str, timeout_ms: int = 1500) -> None:
        self.status_label.setText(message)
        QTimer.singleShot(timeout_ms, lambda: self._clear_status_if_unchanged(message))

    def _clear_status_if_unchanged(self, message: str) -> None:
        if self.status_label.text() == message:
            self.status_label.setText("")

    # Finishing: validation, summary, delete, rename, DB update

    def finish_editing(self, only_processed: bool = False) -> None:
        if not self.pairs or self.batch_pairs is not None:
            return
        # capture whatever input is still pending
        self._sync_fields_to_pair()

        if only_processed:
            # Only consider images that were already touched (tag
            # entered/saved OR marked for deletion). `pair.edited` is
            # set in exactly those two cases.
            scope_pairs = [p for p in self.pairs if p.edited]
            skipped_pairs = [p for p in self.pairs if not p.edited]
            if not scope_pairs:
                QMessageBox.information(
                    self,
                    "Keine bearbeiteten Bilder",
                    "Es wurde noch kein Bild getaggt oder zum Löschen "
                    "markiert. Es gibt daher nichts, das jetzt "
                    "abgeschlossen werden könnte.",
                )
                return
        else:
            scope_pairs = self.pairs
            skipped_pairs = []

        kept_pairs = [p for p in scope_pairs if not p.marked_delete]
        deleted_pairs = [p for p in scope_pairs if p.marked_delete]

        # Check required tags before anything else happens (only for
        # images in the current scope - skipped, not-yet-edited images
        # aren't touched here).
        missing = renamer.validate_required_tags(kept_pairs, self.tag_definitions)
        if missing:
            first_pair, first_gaps = missing[0]
            index_of_first = next(
                i for i, p in enumerate(self.pairs) if p is first_pair
            )
            self.current_index = index_of_first
            self._show_current()
            names = ", ".join(sorted({name for _, gaps in missing for name in gaps}))
            QMessageBox.warning(
                self,
                "Pflicht-Tags fehlen",
                f"{len(missing)} Bild(er) haben noch nicht ausgefüllte "
                f"Pflicht-Tags ({names}).\n\n"
                f"Das erste betroffene Bild wird jetzt angezeigt. Bitte "
                f"vervollständige alle Pflicht-Tags, bevor die "
                f"Bearbeitung abgeschlossen werden kann.",
            )
            return

        # One global question: which OPTIONAL tags should also go into
        # filenames? ALL defined optional tags are always offered -
        # regardless of whether a value was entered for them in this
        # run (the user is setting the rule for this tag type as a
        # whole). Required tags are always included (see
        # renamer.assign_ids_and_new_names) and so aren't asked about here.
        optional_tag_names = [t.name for t in self.tag_definitions if not t.required]
        if optional_tag_names:
            tag_dialog = TagFilenameDialog(optional_tag_names, parent=self)
            tag_dialog.exec()
            choices = tag_dialog.get_choices()
            for pair in kept_pairs:
                pair.tag_include_in_filename.update(choices)

        # Resolve capture times for any pair that skipped being shown
        # (see _prepare_capture_datetimes) - assign_ids_and_new_names
        # needs them for every pair to build the filenames below.
        self._prepare_capture_datetimes(kept_pairs)

        # Compute preliminary new filenames (in memory only, no file is
        # touched) - so the dialog can show exactly what each file
        # will be named afterwards.
        renamer.assign_ids_and_new_names(
            kept_pairs, self.tag_definitions, date_offsets=self.date_offsets
        )

        dialog = SummaryDialog(
            kept_pairs, deleted_pairs, parent=self, skipped_count=len(skipped_pairs)
        )
        if dialog.exec() != SummaryDialog.Accepted:
            return

        keep_count = len(kept_pairs)
        delete_count = len(deleted_pairs)

        try:
            self._finalize(scope_pairs)
        except OSError as exc:
            QMessageBox.critical(self, "Fehler bei der Verarbeitung", str(exc))
            return

        message = (
            f"Verarbeitung abgeschlossen.\n\n"
            f"Behalten: {keep_count} Bilder\n"
            f"Gelöscht: {delete_count} Bilder"
        )
        if skipped_pairs:
            message += (
                f"\n\n{len(skipped_pairs)} unbearbeitete Bilder wurden "
                f"NICHT verändert und liegen weiterhin im Ordner - "
                f"starte das Programm erneut auf demselben Ordner, um sie "
                f"später zu bearbeiten."
            )

        QMessageBox.information(self, "Fertig", message)

        self.pairs = []
        self.current_index = 0
        self._undo_stack = []
        self.session_finished.emit()

    def _prepare_capture_datetimes(self, pairs: List[ImagePair]) -> None:
        """
        Pre-resolves pair.capture_datetime for every pair that doesn't
        have it yet. Normally already cached from being shown in the
        viewer (ImagePair.ensure_capture_datetime) - only pairs that
        skipped being shown (e.g. the other images of a batch, or
        "nur bearbeitete Bilder abschließen") still need it here, which
        can mean one exiftool subprocess call per such pair.
        assign_ids_and_new_names() needs every pair's date to build
        the filenames the summary dialog is about to show, so doing
        this silently would otherwise freeze the UI right before the
        summary appears with no feedback at all.
        """
        pending = [p for p in pairs if p.capture_datetime is None]
        if not pending:
            return
        progress = ProgressDialog(
            "Bilder werden vorbereitet...", len(pending), parent=self
        )
        progress.show()
        progress.set_progress(0)
        for index, pair in enumerate(pending, start=1):
            pair.ensure_capture_datetime()
            progress.set_progress(index)
        progress.close()

    def _finalize(self, target_pairs: List[ImagePair]) -> None:
        deleted_count = sum(1 for p in target_pairs if p.marked_delete)
        kept_count = len(target_pairs) - deleted_count
        total_steps = deleted_count + kept_count * 2

        progress = ProgressDialog(
            "Änderungen werden angewendet...", total_steps, parent=self
        )
        progress.show()
        progress.set_progress(0)

        try:
            # 1. remove deleted files (only within target_pairs - images
            #    outside this scope stay untouched)
            progress.set_label("Dateien werden gelöscht...")
            kept_pairs, _deleted_paths = renamer.finalize_pairs(
                target_pairs,
                on_progress=lambda done, _total: progress.set_progress(done),
            )

            # Save the original names/paths BEFORE renaming, so they
            # stay traceable in the DB regardless of the new filename.
            original_info = {
                id(pair): {
                    "jpg_name": pair.jpg_path.name if pair.jpg_path else None,
                    "raw_name": pair.raw_path.name if pair.raw_path else None,
                    "jpg_path": str(pair.jpg_path) if pair.jpg_path else None,
                    "raw_path": str(pair.raw_path) if pair.raw_path else None,
                }
                for pair in kept_pairs
            }

            # 2. assign IDs per capture day (the tag choice was already
            #    made in finish_editing(); recomputed here just to
            #    keep state consistent in case nothing changed in
            #    between)
            renamer.assign_ids_and_new_names(
                kept_pairs, self.tag_definitions, date_offsets=self.date_offsets
            )

            # 3. rename files
            progress.set_label("Dateien werden umbenannt...")
            renamer.rename_pairs_on_disk(
                kept_pairs,
                on_progress=lambda done, _total: progress.set_progress(
                    deleted_count + done
                ),
            )

            # 4. update the database
            progress.set_label("Datenbank wird aktualisiert...")
            now = datetime.now(timezone.utc).isoformat()
            for db_index, pair in enumerate(kept_pairs, start=1):
                info = original_info[id(pair)]

                photo = Photo(
                    id=None,
                    original_jpg_name=info["jpg_name"],
                    original_raw_name=info["raw_name"],
                    original_jpg_path=info["jpg_path"],
                    original_raw_path=info["raw_path"],
                    new_filename=pair.new_stem,
                    current_jpg_path=str(pair.jpg_path) if pair.jpg_path else None,
                    current_raw_path=str(pair.raw_path) if pair.raw_path else None,
                    capture_datetime=(
                        pair.capture_datetime.isoformat()
                        if pair.capture_datetime
                        else None
                    ),
                    created=now,
                )
                photo_id = self.db.insert_photo(photo)

                for tag_name, value in pair.tag_values.items():
                    value = value.strip()
                    if not value:
                        continue
                    tag_id = self.db.get_or_create_tag(tag_name)
                    self.db.insert_photo_tag(
                        photo_id,
                        tag_id,
                        value,
                        pair.tag_include_in_filename.get(tag_name, False),
                    )

                progress.set_progress(deleted_count + kept_count + db_index)
        finally:
            progress.close()
