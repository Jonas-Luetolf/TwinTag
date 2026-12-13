"""
Widget that shows one image (the JPG, if present - for a lone RAW, the
camera preview embedded in the RAW file is extracted via exiftool and
kept in memory instead, see gui.thumbnails.load_full_pixmap and
exif_reader.extract_embedded_preview) plus its tag input fields.

No hardcoded fields - one input with autocomplete is generated
dynamically per tag defined in the database (see
database.models.TagDefinition). Required tags get a "*" in their label.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QEvent, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCompleter,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from twintag.database.models import TagDefinition
from twintag.gui.thumbnails import load_full_pixmap
from twintag.models.image_pair import ImagePair


class TagLineEdit(QLineEdit):
    """
    QLineEdit with Tab-completion: pressing TAB completes the current
    text to the best match from the attached QCompleter. If a popup
    entry is already highlighted, that one is used; otherwise the best
    match for the typed prefix. With no match (or an exact match
    already), TAB behaves normally (moves focus to the next field).

    Caught in `event()`, not `keyPressEvent()` - Qt already treats
    Tab/Backtab as a focus-change request at the QWidget level
    (`focusNextPrevChild`) before `keyPressEvent()` ever runs, so
    overriding `keyPressEvent()` alone would never catch Tab.
    """

    def event(self, event) -> bool:  # noqa: N802 (Qt naming convention)
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Tab:
            completer = self.completer()
            if completer is not None and self._complete_to_best_match(completer):
                return True  # event consumed: focus stays in this field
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
        self.end(False)  # cursor to the end, no selection
        popup.hide()
        return True


class ImageViewer(QWidget):
    """Shows an ImagePair and lets the user edit all defined tags."""

    # Fires whenever the user changes a tag field.
    field_changed = Signal()
    # "Exportieren..." clicked - EditingPanel owns the actual file
    # move/save-dialog logic (see EditingPanel.export_current), this
    # widget only reports the click.
    export_requested = Signal()

    def __init__(
        self,
        tag_definitions: Optional[List[TagDefinition]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._tag_definitions: List[TagDefinition] = tag_definitions or []
        self._tag_fields: Dict[str, QLineEdit] = {}
        self._current_pair: Optional[ImagePair] = None
        # Cache for the full (unscaled) pixmap of the currently shown
        # pair - avoids reloading from disk (or re-running exiftool for
        # a lone RAW's preview) on every resizeEvent (e.g. dragging the
        # window). Identity comparison (see CLAUDE.md pitfall 4), not `==`.
        self._cached_pixmap_pair: Optional[ImagePair] = None
        self._cached_pixmap: Optional[QPixmap] = None
        self._build_ui()

    # UI setup

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setSpacing(16)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        # Card 1: image + info
        image_card = QFrame()
        image_card.setObjectName("card")
        image_card_layout = QVBoxLayout(image_card)
        image_card_layout.setContentsMargins(22, 20, 22, 20)
        image_card_layout.setSpacing(12)

        image_heading_row = QHBoxLayout()
        image_heading = QLabel("Bild")
        image_heading.setObjectName("heading")
        image_heading_row.addWidget(image_heading)
        image_heading_row.addStretch(1)

        self.open_external_button = QPushButton("Im Systembetrachter öffnen")
        self.open_external_button.setToolTip(
            "Öffnet das Bild im Standard-Bildbetrachter des Betriebssystems "
            "(z.B. zum genaueren Zoomen). Bei einem RAW ohne JPG wird die "
            "RAW-Datei direkt geöffnet - ob der Betrachter sie darstellen "
            "kann, hängt vom Betriebssystem/den installierten Programmen ab."
        )
        self.open_external_button.setEnabled(False)
        self.open_external_button.clicked.connect(self._open_in_system_viewer)
        image_heading_row.addWidget(self.open_external_button)

        self.export_button = QPushButton("Exportieren...")
        self.export_button.setToolTip(
            "Speichert das Bild (bei einem Paar: JPG UND RAW) an einem "
            "frei wählbaren Ort und entfernt es aus dieser Sitzung - für "
            "Bilder, die behalten, aber nicht umbenannt/gelöscht oder in "
            "die Datenbank aufgenommen werden sollen."
        )
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_requested.emit)
        image_heading_row.addWidget(self.export_button)

        image_card_layout.addLayout(image_heading_row)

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

        # Info section (not editable)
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

        # Card 2: tag input fields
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
        # Remove existing rows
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

    # Public API

    def set_tag_definitions(self, tag_definitions: List[TagDefinition]) -> None:
        """Rebuilds the input fields after the tag definitions change."""
        self._tag_definitions = tag_definitions
        self._rebuild_tag_fields()

    def set_tag_value_suggestions(self, tag_name: str, values: List[str]) -> None:
        """Sets the autocomplete suggestions for one tag field."""
        field_widget = self._tag_fields.get(tag_name)
        if field_widget is None:
            return
        completer = QCompleter(values, field_widget)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        field_widget.setCompleter(completer)

    def load_pair(self, pair: ImagePair) -> None:
        """Shows the given image pair in the UI."""
        self._current_pair = pair
        self.open_external_button.setEnabled(True)
        self.export_button.setEnabled(True)

        # Only reload/re-extract the full pixmap if the pair actually
        # changed - resizeEvent() calls load_pair() with the same pair
        # again just to rescale it.
        if self._cached_pixmap_pair is not pair:
            self._cached_pixmap_pair = pair
            self._cached_pixmap = load_full_pixmap(pair)

        if self._cached_pixmap is None:
            if pair.jpg_path is not None:
                self.image_label.setText(
                    f"Bild konnte nicht geladen werden:\n{pair.jpg_path.name}"
                )
            else:
                # Lone RAW with no extractable preview (exiftool
                # missing, or the file has none of the known preview
                # tags). Tagging/renaming still works, just no preview.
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

        # Loaded lazily (see ImagePair.ensure_capture_datetime) -
        # skipped during scan on purpose, so a large folder doesn't
        # need hundreds of exiftool calls before the first image shows.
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

    def _open_in_system_viewer(self) -> None:
        """
        Opens the currently shown image in the OS's default image viewer
        (e.g. for zooming in further than this app's preview allows).
        QDesktopServices.openUrl() delegates to the platform's own
        file-association mechanism, so this needs no per-OS branching
        and works unchanged on Linux, Windows and macOS.
        """
        if self._current_pair is None:
            return
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self._current_pair.display_path))
        )

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming convention)
        super().resizeEvent(event)
        if self._current_pair is not None:
            # Rescale the image on resize
            self.load_pair(self._current_pair)

    def current_input(self) -> Dict[str, str]:
        """Current tag values (tag name -> value) from the input fields."""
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
