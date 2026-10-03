"""
Editing window (EditWindow): one import/tagging session for a folder.

Opened by the launcher window (gui.launcher_window.MainWindow) after a
database and folder are picked there.

Flow:
1. Scan the folder, show an overview (OverviewDialog)
2. On confirmation: go through images one by one (ImageViewer),
   capture all defined tags or mark an image for deletion
3. On finish: check all required tags are filled in; ask once which
   optional tags should go into filenames; show a summary (SummaryDialog)
4. On confirmation: delete files, assign IDs, rename, update the DB

No hardcoded image attributes (like the old "Loktyp"/"Loknummer") -
every attribute is a freely defined tag (see
database.models.TagDefinition), created in the launcher window via
"Neue Datenbank erstellen...". So the tool works for any photo
category, not just trainspotting.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from twintag.database.database import Database
from twintag.database.models import Photo, TagDefinition
from twintag.gui.dialogs import (
    AlreadyFormattedDialog,
    OverviewDialog,
    SummaryDialog,
    TagFilenameDialog,
)
from twintag.gui.image_viewer import ImageViewer
from twintag.image_processing import renamer
from twintag.image_processing.exif_reader import exiftool_available
from twintag.image_processing.scanner import detect_existing_format, scan_folder
from twintag.models.image_pair import ImagePair


class EditWindow(QMainWindow):
    """A self-contained window for editing exactly one folder."""

    def __init__(self, db: Database, folder: Path, recursive: bool = False):
        super().__init__()
        self.db = db
        self.folder = Path(folder)
        self.recursive = recursive

        self.pairs: List[ImagePair] = []
        self.current_index: int = 0
        # Undo stack: list of (pair_index, snapshot_before_the_action)
        self._undo_stack: List[tuple[int, dict]] = []

        # {date: highest already-assigned ID} - comes from files the
        # scan recognized as already in the target format and that
        # are NOT being re-tagged (see AlreadyFormattedDialog). New IDs
        # for that date continue from here instead of starting at 1.
        self.date_offsets: dict = {}

        # Defined tags (required + optional), created in the launcher
        # window via "Neue Datenbank erstellen...".
        self.tag_definitions: List[TagDefinition] = self.db.get_tag_definitions()

        self.setWindowTitle(f"TwinTag - Bearbeitung: {self.folder.name}")
        self.resize(1000, 800)

        self._build_ui()
        self._setup_shortcuts()

        # Scan only after the event loop starts, so the window is
        # already visible when the dialog appears.
        QTimer.singleShot(0, self.start_workflow)

    # ------------------------------------------------------------------ #
    # UI setup
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        self.viewer = ImageViewer(self.tag_definitions)
        for tag_def in self.tag_definitions:
            self.viewer.set_tag_value_suggestions(
                tag_def.name, self.db.get_tag_value_suggestions(tag_def.id)
            )
        layout.addWidget(self.viewer, stretch=1)

        # Navigation/action buttons. These always work, regardless of
        # whether keyboard focus is in an input field (where arrow
        # keys would otherwise move the text cursor instead).
        button_row = QHBoxLayout()
        button_row.setSpacing(10)

        self.prev_button = QPushButton("\u25c0 Vorheriges Bild")
        self.prev_button.clicked.connect(self.go_previous)
        button_row.addWidget(self.prev_button)

        self.save_next_button = QPushButton("Speichern & Weiter \u25b6 (Enter)")
        self.save_next_button.setObjectName("primaryButton")
        self.save_next_button.clicked.connect(self.save_and_next)
        button_row.addWidget(self.save_next_button)

        self.delete_button = QPushButton("Zum L\u00f6schen markieren (Entf)")
        self.delete_button.setObjectName("dangerButton")
        self.delete_button.clicked.connect(self.mark_delete_current)
        button_row.addWidget(self.delete_button)

        self.undo_button = QPushButton("R\u00fcckg\u00e4ngig (Strg+Z)")
        self.undo_button.clicked.connect(self.undo)
        button_row.addWidget(self.undo_button)

        layout.addLayout(button_row)

        # Second row: copy tags from the previous image (only enabled
        # when there is a previous image).
        button_row_2 = QHBoxLayout()
        button_row_2.setSpacing(10)

        self.copy_prev_button = QPushButton(
            "Tags von vorherigem Bild \u00fcbernehmen & Speichern"
        )
        self.copy_prev_button.setToolTip(
            "\u00dcbernimmt die Tag-Werte des vorherigen Bildes 1:1, "
            "speichert direkt und wechselt zum n\u00e4chsten Bild. Zum "
            "L\u00f6schen markierte Bilder werden dabei \u00fcbersprungen - "
            "die Werte stammen vom letzten nicht markierten Bild davor."
        )
        self.copy_prev_button.clicked.connect(self.copy_tags_from_previous_and_next)
        button_row_2.addWidget(self.copy_prev_button)

        layout.addLayout(button_row_2)

        self.finish_button = QPushButton("Bearbeitung abschlie\u00dfen")
        self.finish_button.clicked.connect(self.finish_editing)
        layout.addWidget(self.finish_button)

        self.finish_processed_button = QPushButton(
            "Fr\u00fch abschlie\u00dfen (nur bereits bearbeitete Bilder)"
        )
        self.finish_processed_button.setToolTip(
            "Verarbeitet nur Bilder, die bereits getaggt oder zum L\u00f6schen "
            "markiert wurden. Noch unber\u00fchrte Bilder (keine Tags gesetzt) "
            "bleiben unver\u00e4ndert im Ordner liegen."
        )
        self.finish_processed_button.clicked.connect(
            lambda: self.finish_editing(only_processed=True)
        )
        layout.addWidget(self.finish_processed_button)

        self.setCentralWidget(central)

        self.setStatusBar(QStatusBar())
        self.position_label = QLabel("")
        self.statusBar().addPermanentWidget(self.position_label)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=self.save_and_next)
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=self.go_previous)
        QShortcut(QKeySequence(Qt.Key_Return), self, activated=self.save_and_next)
        QShortcut(QKeySequence(Qt.Key_Enter), self, activated=self.save_and_next)
        QShortcut(QKeySequence(Qt.Key_Delete), self, activated=self.mark_delete_current)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo)

    # ------------------------------------------------------------------ #
    # Workflow: scan + overview
    # ------------------------------------------------------------------ #

    def start_workflow(self) -> None:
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
                self.close()
                return

        try:
            scan_result = scan_folder(self.folder, recursive=self.recursive)
        except (NotADirectoryError, OSError) as exc:
            QMessageBox.critical(self, "Fehler beim Scannen", str(exc))
            self.close()
            return

        if scan_result.pair_count == 0:
            QMessageBox.information(
                self,
                "Keine Bilder gefunden",
                "Im angegebenen Ordner wurden keine gültigen JPG/RAW-Paare gefunden.",
            )
            self.close()
            return

        dialog = OverviewDialog(scan_result, parent=self)
        if dialog.exec() != OverviewDialog.Accepted:
            self.close()
            return

        all_pairs = scan_result.pairs
        already_formatted = scan_result.already_formatted_pairs

        skip_pairs: List[ImagePair] = []
        if already_formatted:
            already_dialog = AlreadyFormattedDialog(already_formatted, parent=self)
            already_dialog.exec()
            for pair in already_formatted:
                if not already_dialog.should_retag(pair):
                    skip_pairs.append(pair)

        # Skipped files are NOT included in editing (left untouched on
        # disk). Their existing ID is recorded per date as the start
        # value for new IDs.
        self.date_offsets = {}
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
            self.close()
            return

        for pair in self.pairs:
            pair.tag_values = {tag_def.name: "" for tag_def in self.tag_definitions}
        self.current_index = 0
        self._show_current()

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

    # ------------------------------------------------------------------ #
    # Navigation & display
    # ------------------------------------------------------------------ #

    def _show_current(self) -> None:
        if not self.pairs:
            return
        pair = self.pairs[self.current_index]
        self.viewer.load_pair(pair)
        self.position_label.setText(
            f"Bild {self.current_index + 1} / {len(self.pairs)}"
        )
        self.prev_button.setEnabled(self.current_index > 0)
        self.copy_prev_button.setEnabled(self.current_index > 0)

    def save_and_next(self) -> None:
        """
        ENTER / right arrow / "Speichern & Weiter" button: saves the
        current input for the shown image (with an undo entry) and
        moves to the next one. On the last image, asks whether to
        finish editing instead.
        """
        if not self.pairs:
            return
        self._sync_fields_to_pair()
        self._refresh_all_tag_suggestions()

        if self.current_index >= len(self.pairs) - 1:
            self.statusBar().showMessage("Gespeichert.", 1500)
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self.statusBar().showMessage("Gespeichert.", 1500)

    def go_previous(self) -> None:
        if not self.pairs:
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

    # ------------------------------------------------------------------ #
    # Editing actions
    # ------------------------------------------------------------------ #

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
        DELETE / "Zum Löschen markieren" button: marks the current
        image for deletion (or unmarks it) and moves straight to the
        next image - same as saving tags via "Speichern & Weiter". On
        the last image, asks whether to finish editing instead.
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

        if self.current_index >= len(self.pairs) - 1:
            self._show_current()
            self.statusBar().showMessage(message, 1500)
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self.statusBar().showMessage(message, 1500)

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
        "Tags von vorherigem Bild übernehmen & Speichern" button: copies
        the previous image's tag values 1:1 into the currently shown
        image, saves it (with an undo entry), and moves to the next
        image - same as "Speichern & Weiter". The "previous image" is
        the last one before this that isn't marked for deletion;
        marked images are skipped. Does nothing if there is none.
        """
        if not self.pairs or self.current_index <= 0:
            return

        previous_index = self._previous_kept_index()
        if previous_index < 0:
            self.statusBar().showMessage(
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
            self.statusBar().showMessage("Tags übernommen und gespeichert.", 1500)
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self.statusBar().showMessage("Tags übernommen und gespeichert.", 1500)

    def undo(self) -> None:
        """CTRL+Z: undoes the last action."""
        if not self._undo_stack:
            self.statusBar().showMessage("Nichts rückgängig zu machen.", 1500)
            return
        index, snapshot = self._undo_stack.pop()
        self.pairs[index].restore(snapshot)
        self.current_index = index
        self._show_current()
        self.statusBar().showMessage("Letzte Aktion rückgängig gemacht.", 1500)

    # ------------------------------------------------------------------ #
    # Finishing: validation, summary, delete, rename, DB update
    # ------------------------------------------------------------------ #

    def finish_editing(self, only_processed: bool = False) -> None:
        if not self.pairs:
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
        self.close()

    def _finalize(self, target_pairs: List[ImagePair]) -> None:
        # 1. remove deleted files (only within target_pairs - images
        #    outside this scope stay untouched)
        kept_pairs, _deleted_paths = renamer.finalize_pairs(target_pairs)

        # Save the original names/paths BEFORE renaming, so they stay
        # traceable in the DB regardless of the new filename.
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
        #    made in finish_editing(); recomputed here just to keep
        #    state consistent in case nothing changed in between)
        renamer.assign_ids_and_new_names(
            kept_pairs, self.tag_definitions, date_offsets=self.date_offsets
        )

        # 3. rename files
        renamer.rename_pairs_on_disk(kept_pairs)

        # 4. update the database
        now = datetime.now(timezone.utc).isoformat()
        for pair in kept_pairs:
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
