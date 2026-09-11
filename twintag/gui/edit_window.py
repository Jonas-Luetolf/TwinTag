"""
Bearbeitungsfenster (EditWindow): eine einzelne Import-/Tagging-Sitzung
für einen Ordner.

Wird vom Startfenster (gui.launcher_window.MainWindow) geöffnet, nachdem
Datenbank und Ordner dort ausgewählt wurden.

Ablauf:
1. Ordner scannen, Übersicht anzeigen (OverviewDialog)
2. Bei Bestätigung: Bilder einzeln durchgehen (ImageViewer), alle
   definierten Tags erfassen bzw. Bild zum Löschen markieren
3. Beim Abschluss: Prüfung, ob alle Pflicht-Tags ausgefüllt sind;
   einmalige Abfrage, welche optionalen Tags in die Dateinamen sollen;
   Zusammenfassung anzeigen (SummaryDialog)
4. Bei Bestätigung: Dateien löschen, IDs vergeben, umbenennen,
   Datenbank aktualisieren

Es gibt keine fest einprogrammierten Bild-Attribute (wie früher
"Loktyp"/"Loknummer") mehr - alle Attribute sind frei definierbare Tags
(siehe database.models.TagDefinition), die im Startfenster über "Neue Datenbank
erstellen..." angelegt werden. Damit ist das Tool für beliebige Foto-Kategorien
verwendbar, nicht nur für Trainspotting.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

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
    """Ein eigenständiges Fenster für die Bearbeitung genau eines Ordners."""

    def __init__(self, db: Database, folder: Path, recursive: bool = False):
        super().__init__()
        self.db = db
        self.folder = Path(folder)
        self.recursive = recursive

        self.pairs: List[ImagePair] = []
        self.current_index: int = 0
        # Undo-Stack: Liste von (pair_index, snapshot_vor_der_aktion)
        self._undo_stack: List[tuple[int, dict]] = []

        # {datum: höchste bereits vergebene ID} - stammt von Dateien, die
        # beim Scan bereits im Zielformat erkannt und NICHT erneut
        # getaggt wurden (siehe AlreadyFormattedDialog). Neue IDs für
        # dasselbe Datum schließen daran an, statt bei 1 zu beginnen.
        self.date_offsets: dict = {}

        # Definierte Tags (Pflicht + optional). Werden im Startfenster
        # über "Neue Datenbank erstellen..." angelegt.
        self.tag_definitions: List[TagDefinition] = self.db.get_tag_definitions()

        self.setWindowTitle(f"TwinTag - Bearbeitung: {self.folder.name}")
        self.resize(1000, 800)

        self._build_ui()
        self._setup_shortcuts()

        # Scan erst nach dem Start der Event-Loop ausführen, damit das
        # Fenster bereits sichtbar ist, wenn der Dialog erscheint.
        QTimer.singleShot(0, self.start_workflow)

    # ------------------------------------------------------------------ #
    # UI-Aufbau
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

        # Navigations- und Aktions-Buttons. Diese funktionieren immer,
        # unabhängig davon, ob der Tastaturfokus gerade in einem
        # Eingabefeld liegt (dort fangen die Pfeiltasten sonst den
        # Textcursor statt die Bildnavigation).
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

        # Zweite Zeile: Tags vom vorherigen Bild übernehmen (nur aktiv,
        # wenn es ein vorheriges Bild gibt).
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
    # Workflow: Scan + Übersicht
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

        # Übersprungene Dateien fließen NICHT in die Bearbeitung ein
        # (unverändert auf der Festplatte belassen). Ihre bereits
        # vergebene ID wird pro Datum als Startwert für neue IDs vorgemerkt.
        self.date_offsets = {}
        for pair in skip_pairs:
            if pair.existing_date is None or pair.existing_id is None:
                continue
            current_max = self.date_offsets.get(pair.existing_date, 0)
            self.date_offsets[pair.existing_date] = max(current_max, pair.existing_id)

        # WICHTIG: Zusätzlich auch die höchste bereits vergebene ID pro
        # Aufnahmetag aus der GESAMTEN Datenbank berücksichtigen - nicht
        # nur aus dem aktuell gescannten Ordner. Die Datenbank ist global
        # und kennt alle in früheren Läufen verarbeiteten Fotos, auch
        # wenn diese inzwischen in einen anderen Ordner verschoben oder
        # archiviert wurden. Ohne das würden neue Bilder desselben
        # Aufnahmetags aus einem ANDEREN Import wieder bei ID 1 beginnen
        # und mit bereits vergebenen IDs kollidieren.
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
        Ermittelt pro Aufnahmetag die höchste bereits in der Datenbank
        vergebene ID, indem der Dateiname (new_filename) aller bisher
        verarbeiteten Fotos ausgewertet wird - unabhängig davon, aus
        welchem Ordner sie ursprünglich importiert wurden oder ob sie
        inzwischen verschoben/archiviert wurden.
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
    # Navigation & Anzeige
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
        ENTER / Pfeil rechts / Button "Speichern & Weiter": speichert die
        aktuellen Eingaben für das angezeigte Bild (mit Undo-Eintrag) und
        wechselt danach zum nächsten Bild. Am letzten Bild wird
        stattdessen gefragt, ob die Bearbeitung abgeschlossen werden soll.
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
        # Aktuell im Formular stehende Eingaben werden beim Verlassen des
        # Bildes ebenfalls übernommen, damit keine Tipparbeit verloren geht.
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
    # Bearbeitungsaktionen
    # ------------------------------------------------------------------ #

    def _sync_fields_to_pair(self) -> None:
        """Übernimmt die aktuellen Formularwerte in das angezeigte Paar (mit Undo-Eintrag)."""
        if not self.pairs:
            return
        pair = self.pairs[self.current_index]
        tag_values = self.viewer.current_input()
        if tag_values == pair.tag_values:
            return  # keine Änderung

        self._undo_stack.append((self.current_index, pair.snapshot()))

        pair.tag_values = tag_values
        pair.edited = True

    def _refresh_all_tag_suggestions(self) -> None:
        """
        Aktualisiert die Autovervollständigung aller Tag-Felder.

        Kombiniert bereits in der Datenbank gespeicherte Werte (aus
        früheren Läufen) mit den Werten, die in der AKTUELLEN Sitzung
        bereits bei anderen Bildern eingegeben wurden - so werden neu
        eingegebene Werte sofort als Vorschlag für die nächsten Bilder
        verfügbar, auch bevor irgendetwas final gespeichert wurde.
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
        DELETE / Button "Zum Löschen markieren": markiert das aktuelle
        Bild zum Löschen (bzw. hebt die Markierung wieder auf) und
        wechselt danach direkt zum nächsten Bild - genau wie beim
        Speichern der Tags über "Speichern & Weiter". Am letzten Bild
        wird stattdessen gefragt, ob die Bearbeitung abgeschlossen
        werden soll.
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
        Index des letzten Bildes vor `current_index`, das NICHT zum
        Löschen markiert ist. -1, falls es kein solches Bild gibt.
        Zum Löschen markierte Bilder werden übersprungen, weil ihre Tags
        gleich wieder verworfen würden.
        """
        for i in range(self.current_index - 1, -1, -1):
            if not self.pairs[i].marked_delete:
                return i
        return -1

    def copy_tags_from_previous_and_next(self) -> None:
        """
        Button "Tags von vorherigem Bild übernehmen & Speichern":
        übernimmt die Tag-Werte des vorherigen Bildes 1:1 in das aktuell
        angezeigte Bild, speichert das (mit Undo-Eintrag) und wechselt
        danach zum nächsten Bild - genau wie bei "Speichern & Weiter".
        Als "vorheriges Bild" gilt das letzte davorliegende Bild, das
        nicht zum Löschen markiert ist; markierte Bilder werden
        übersprungen. Gibt es kein solches Bild, passiert nichts.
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
            # Wir navigieren nicht weg (letztes Bild) - der Viewer zeigt
            # sonst noch die alten (leeren) Formularfelder an. Würde
            # finish_editing() jetzt starten, würde es diese veralteten
            # Feldwerte auslesen und die gerade kopierten Tags wieder
            # überschreiben. Deshalb hier explizit den Viewer aktualisieren.
            self._show_current()
            self.statusBar().showMessage("Tags übernommen und gespeichert.", 1500)
            self._ask_finish_at_end()
            return
        self.current_index += 1
        self._show_current()
        self.statusBar().showMessage("Tags übernommen und gespeichert.", 1500)

    def undo(self) -> None:
        """CTRL+Z: letzte Aktion rückgängig machen."""
        if not self._undo_stack:
            self.statusBar().showMessage("Nichts rückgängig zu machen.", 1500)
            return
        index, snapshot = self._undo_stack.pop()
        self.pairs[index].restore(snapshot)
        self.current_index = index
        self._show_current()
        self.statusBar().showMessage("Letzte Aktion rückgängig gemacht.", 1500)

    # ------------------------------------------------------------------ #
    # Abschluss: Validierung, Zusammenfassung, Löschen, Umbenennen, DB-Update
    # ------------------------------------------------------------------ #

    def finish_editing(self, only_processed: bool = False) -> None:
        if not self.pairs:
            return
        # letzte offene Eingabe noch übernehmen
        self._sync_fields_to_pair()

        if only_processed:
            # Nur Bilder berücksichtigen, die bereits angefasst wurden
            # (Tag eingegeben/gespeichert ODER zum Löschen markiert).
            # `pair.edited` wird in genau diesen beiden Fällen gesetzt.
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

        # Pflicht-Tags prüfen, bevor irgendetwas weiter passiert
        # (nur für Bilder im aktuellen Umfang - übersprungene, noch nicht
        # bearbeitete Bilder werden dabei nicht angerührt).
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

        # Einmalige, globale Abfrage: welche OPTIONALEN Tags sollen
        # zusätzlich in die Dateinamen übernommen werden? Es werden
        # IMMER ALLE definierten optionalen Tags zur Auswahl angeboten -
        # unabhängig davon, ob für sie in diesem Durchlauf schon ein Wert
        # eingegeben wurde (der Benutzer legt damit die Regel für diesen
        # Tag-Typ grundsätzlich fest). Pflicht-Tags werden automatisch
        # aufgenommen (siehe renamer.assign_ids_and_new_names) und daher
        # hier nicht abgefragt.
        optional_tag_names = [t.name for t in self.tag_definitions if not t.required]
        if optional_tag_names:
            tag_dialog = TagFilenameDialog(optional_tag_names, parent=self)
            tag_dialog.exec()
            choices = tag_dialog.get_choices()
            for pair in kept_pairs:
                pair.tag_include_in_filename.update(choices)

        # Vorläufige neue Dateinamen berechnen (rein im Speicher, keine
        # Datei wird dabei angefasst) - damit der Dialog exakt zeigen
        # kann, wie jede Datei nachher heißen wird.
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
        # 1. gelöschte Dateien entfernen (nur innerhalb von target_pairs -
        #    Bilder außerhalb des Umfangs bleiben unangetastet)
        kept_pairs, _deleted_paths = renamer.finalize_pairs(target_pairs)

        # Ursprüngliche Namen/Pfade VOR dem Umbenennen sichern, damit sie
        # unabhängig vom neuen Dateinamen in der DB nachvollziehbar bleiben.
        original_info = {
            id(pair): {
                "jpg_name": pair.jpg_path.name if pair.jpg_path else None,
                "raw_name": pair.raw_path.name if pair.raw_path else None,
                "jpg_path": str(pair.jpg_path) if pair.jpg_path else None,
                "raw_path": str(pair.raw_path) if pair.raw_path else None,
            }
            for pair in kept_pairs
        }

        # 2. IDs pro Aufnahmetag vergeben (Tag-Auswahl wurde bereits in
        #    finish_editing() getroffen, hier nur erneut berechnet, damit
        #    der Zustand konsistent ist, falls sich zwischenzeitlich
        #    nichts geändert hat)
        renamer.assign_ids_and_new_names(
            kept_pairs, self.tag_definitions, date_offsets=self.date_offsets
        )

        # 3. Dateien umbenennen
        renamer.rename_pairs_on_disk(kept_pairs)

        # 4. Datenbank aktualisieren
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
