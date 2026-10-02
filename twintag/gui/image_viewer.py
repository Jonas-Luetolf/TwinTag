"""
Widget zur Anzeige eines einzelnen Bildes (die JPG-Datei, falls
vorhanden - bei einem RAW-Alleingang wird stattdessen das in der
RAW-Datei eingebettete Kamera-Vorschaubild per exiftool extrahiert und
nur im Speicher gehalten, siehe ImageViewer._load_full_pixmap und
exif_reader.extract_embedded_preview) sowie der zugehörigen
Eingabefelder.

Es gibt keine fest einprogrammierten Felder mehr - für jeden in der
Datenbank definierten Tag (siehe database.models.TagDefinition) wird
dynamisch ein Eingabefeld mit Autovervollständigung erzeugt. Pflicht-Tags
werden im Label mit "*" markiert.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCompleter,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from twintag.database.models import TagDefinition
from twintag.image_processing.exif_reader import extract_embedded_preview
from twintag.models.image_pair import ImagePair


class TagLineEdit(QLineEdit):
    """
    QLineEdit mit Tab-Vervollständigung: Beim Drücken von TAB wird der
    aktuelle Text zum besten passenden Vorschlag aus dem angehängten
    QCompleter vervollständigt (analog zum früheren Verhalten des
    editierbaren Loktyp-Dropdowns). Ist bereits ein Eintrag im
    Vorschlags-Popup hervorgehoben, wird dieser übernommen; andernfalls
    der beste Treffer für den bisher eingegebenen Präfix. Gibt es keinen
    passenden Vorschlag (oder stimmt der Text bereits exakt), verhält
    sich TAB wie gewohnt (Fokus wechselt zum nächsten Feld).

    Wichtig: Dies wird in `event()`, nicht in `keyPressEvent()`,
    abgefangen. Qt behandelt Tab/Backtab standardmäßig bereits auf
    QWidget-Ebene als Fokuswechsel-Anfrage (`focusNextPrevChild`), noch
    bevor `keyPressEvent()` aufgerufen wird - ein Override von
    `keyPressEvent()` allein würde für Tab daher nie greifen.
    """

    def event(self, event) -> bool:  # noqa: N802 (Qt-Namenskonvention)
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Tab:
            completer = self.completer()
            if completer is not None and self._complete_to_best_match(completer):
                return True  # Event verbraucht: Fokus bleibt in diesem Feld
        return super().event(event)

    def _complete_to_best_match(self, completer) -> bool:
        popup = completer.popup()
        best_match = None
        if popup.isVisible() and popup.currentIndex().isValid():
            best_match = completer.completionModel().data(popup.currentIndex())
        else:
            completer.setCompletionPrefix(self.text())
            if completer.completionCount() > 0:
                best_match = completer.currentCompletion()

        if not best_match or best_match.lower() == self.text().lower():
            return False

        self.setText(best_match)
        self.end(False)  # Cursor ans Ende, ohne Selektion
        popup.hide()
        return True


class ImageViewer(QWidget):
    """Zeigt ein ImagePair an und erlaubt das Bearbeiten aller definierten Tags."""

    # Wird ausgelöst, sobald der Benutzer ein Tag-Feld ändert.
    field_changed = Signal()

    def __init__(
        self,
        tag_definitions: Optional[List[TagDefinition]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._tag_definitions: List[TagDefinition] = tag_definitions or []
        self._tag_fields: Dict[str, QLineEdit] = {}
        self._current_pair: Optional[ImagePair] = None
        # Cache für das volle (unskalierte) Pixmap des aktuell gezeigten
        # Paares - vermeidet, bei jedem resizeEvent (z.B. Fenster ziehen)
        # das Bild erneut von der Festplatte zu laden bzw. bei einem RAW
        # ohne JPG exiftool erneut für die Vorschau-Extraktion aufzurufen.
        # Identitätsvergleich (siehe CLAUDE.md Fallstrick 4), nicht `==`.
        self._cached_pixmap_pair: Optional[ImagePair] = None
        self._cached_pixmap: Optional[QPixmap] = None
        self._build_ui()

    # ------------------------------------------------------------------ #
    # UI-Aufbau
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setSpacing(16)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        # --- Karte 1: Bildanzeige + Info ---------------------------------
        image_card = QFrame()
        image_card.setObjectName("card")
        image_card_layout = QVBoxLayout(image_card)
        image_card_layout.setContentsMargins(22, 20, 22, 20)
        image_card_layout.setSpacing(12)

        image_heading = QLabel("Bild")
        image_heading.setObjectName("heading")
        image_card_layout.addWidget(image_heading)

        self.image_label = QLabel("Kein Bild geladen")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(400, 300)
        self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.image_label.setStyleSheet(
            "background-color: #141417; color: #6a6a72; "
            "border-radius: 12px;"
        )
        image_card_layout.addWidget(self.image_label, stretch=1)
        image_card_layout.addSpacing(8)

        # Info-Bereich (nicht editierbar)
        info_form = QFormLayout()
        info_form.setHorizontalSpacing(20)
        info_form.setVerticalSpacing(14)
        info_form.setContentsMargins(0, 6, 0, 0)
        self.filename_label = QLabel("-")
        self.capture_time_label = QLabel("-")
        self.capture_date_label = QLabel("-")
        self.delete_status_label = QLabel("")
        self.delete_status_label.setStyleSheet("color: #e5675f; font-weight: bold;")

        def _row_label(text: str) -> QLabel:
            row_label = QLabel(text)
            row_label.setObjectName("rowLabel")
            return row_label

        info_form.addRow(_row_label("Aktueller Dateiname:"), self.filename_label)
        info_form.addRow(_row_label("Aufnahmezeit:"), self.capture_time_label)
        info_form.addRow(_row_label("Erkannter Aufnahmetag:"), self.capture_date_label)
        info_form.addRow("", self.delete_status_label)
        image_card_layout.addLayout(info_form)

        outer_layout.addWidget(image_card, stretch=1)

        # --- Karte 2: Tag-Eingabefelder -----------------------------------
        tags_card = QFrame()
        tags_card.setObjectName("card")
        tags_card_layout = QVBoxLayout(tags_card)
        tags_card_layout.setContentsMargins(22, 20, 22, 20)
        tags_card_layout.setSpacing(12)

        tags_heading = QLabel("Tags")
        tags_heading.setObjectName("heading")
        tags_card_layout.addWidget(tags_heading)

        self.edit_form = QFormLayout()
        self.edit_form.setHorizontalSpacing(16)
        self.edit_form.setVerticalSpacing(10)
        self._tag_fields = {}
        self._rebuild_tag_fields()
        tags_card_layout.addLayout(self.edit_form)

        if not self._tag_definitions:
            hint = QLabel(
                "Keine Tags definiert. Lege im Startfenster über 'Neue "
                "Datenbank erstellen...' Tags fest (z.B. Loktyp, "
                "Loknummer, Wetter, ...)."
            )
            hint.setWordWrap(True)
            hint.setObjectName("subtleLabel")
            tags_card_layout.addWidget(hint)

        outer_layout.addWidget(tags_card)

    def _rebuild_tag_fields(self) -> None:
        # Bestehende Zeilen entfernen
        while self.edit_form.rowCount() > 0:
            self.edit_form.removeRow(0)
        self._tag_fields = {}

        for tag_def in self._tag_definitions:
            tag_edit = TagLineEdit()
            tag_edit.textChanged.connect(lambda _: self.field_changed.emit())
            self._tag_fields[tag_def.name] = tag_edit

            label_text = tag_def.name + (" *" if tag_def.required else "")
            label = QLabel(label_text)
            if tag_def.required:
                label.setStyleSheet("font-weight: bold;")
            self.edit_form.addRow(label, tag_edit)

    # ------------------------------------------------------------------ #
    # Öffentliche API
    # ------------------------------------------------------------------ #

    def set_tag_definitions(self, tag_definitions: List[TagDefinition]) -> None:
        """Baut die Eingabefelder neu auf, falls sich die Tag-Definitionen ändern."""
        self._tag_definitions = tag_definitions
        self._rebuild_tag_fields()

    def set_tag_value_suggestions(self, tag_name: str, values: List[str]) -> None:
        """Hinterlegt eine Autovervollständigung für ein Tag-Feld."""
        field_widget = self._tag_fields.get(tag_name)
        if field_widget is None:
            return
        completer = QCompleter(values, field_widget)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        field_widget.setCompleter(completer)

    def load_pair(self, pair: ImagePair) -> None:
        """Zeigt das übergebene Bildpaar in der GUI an."""
        self._current_pair = pair

        # Volles Pixmap nur neu laden/extrahieren, wenn sich das Paar
        # tatsächlich geändert hat - resizeEvent() ruft load_pair() mit
        # demselben Paar erneut auf, um nur die Skalierung anzupassen.
        if self._cached_pixmap_pair is not pair:
            self._cached_pixmap_pair = pair
            self._cached_pixmap = self._load_full_pixmap(pair)

        if self._cached_pixmap is None:
            if pair.jpg_path is not None:
                self.image_label.setText(
                    f"Bild konnte nicht geladen werden:\n{pair.jpg_path.name}"
                )
            else:
                # RAW-Alleingang ohne extrahierbares Vorschaubild (kein
                # exiftool verfügbar, oder die Datei enthält keines der
                # bekannten Preview-Tags). Taggen/Umbenennen funktioniert
                # trotzdem, nur die Anzeige entfällt.
                self.image_label.setText(
                    f"Keine Vorschau verfügbar (RAW ohne JPG):\n{pair.raw_path.name}"
                )
            self.image_label.setPixmap(QPixmap())
        else:
            scaled = self._cached_pixmap.scaled(
                self.image_label.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            self.image_label.setPixmap(scaled)
            self.image_label.setToolTip(
                ""
                if pair.jpg_path is not None
                else "Vorschau aus dem in der RAW-Datei eingebetteten "
                "Kamera-JPEG (nicht 1:1 identisch mit einem eigenen "
                "RAW-Konverter, für die Bearbeitung aber ausreichend)."
            )

        self.filename_label.setText(" + ".join(p.name for p in pair.all_paths))

        # Wird lazy nachgeladen (siehe ImagePair.ensure_capture_datetime) -
        # beim Scan bewusst übersprungen, um bei vielen Bildern nicht auf
        # hunderte exiftool-Aufrufe warten zu müssen, bevor überhaupt das
        # erste Bild angezeigt wird.
        pair.ensure_capture_datetime()
        if pair.capture_datetime is not None:
            self.capture_time_label.setText(
                pair.capture_datetime.strftime("%Y-%m-%d %H:%M:%S")
                + f"  ({'EXIF' if pair.capture_time_source == 'exif' else 'Dateisystem-Fallback'})"
            )
            self.capture_date_label.setText(pair.capture_datetime.strftime("%Y-%m-%d"))
        else:
            self.capture_time_label.setText("unbekannt")
            self.capture_date_label.setText("unbekannt")

        self.delete_status_label.setText(
            "ZUM LÖSCHEN MARKIERT" if pair.marked_delete else ""
        )

        for tag_def in self._tag_definitions:
            field_widget = self._tag_fields.get(tag_def.name)
            if field_widget is None:
                continue
            field_widget.blockSignals(True)
            field_widget.setText(pair.tag_values.get(tag_def.name, ""))
            field_widget.blockSignals(False)

    @staticmethod
    def _load_full_pixmap(pair: ImagePair) -> Optional[QPixmap]:
        """
        Lädt das unskalierte Vorschaubild für `pair`: das JPG, falls
        vorhanden, sonst das in der RAW-Datei eingebettete
        Kamera-Vorschaubild (siehe exif_reader.extract_embedded_preview -
        wird nur im Speicher gehalten, nie auf die Festplatte
        geschrieben). None, falls nichts davon geklappt hat.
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

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt-Namenskonvention)
        super().resizeEvent(event)
        if self._current_pair is not None:
            # Bild bei Größenänderung neu skalieren
            self.load_pair(self._current_pair)

    def current_input(self) -> Dict[str, str]:
        """Gibt die aktuellen Tag-Werte (Tag-Name -> Wert) aus den Eingabefeldern zurück."""
        return {
            tag_name: field_widget.text().strip()
            for tag_name, field_widget in self._tag_fields.items()
        }

    def focus_first_field(self) -> None:
        if self._tag_definitions:
            first_field = self._tag_fields.get(self._tag_definitions[0].name)
            if first_field is not None:
                first_field.setFocus()
                first_field.selectAll()
