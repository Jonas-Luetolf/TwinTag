"""
Bestätigungsdialoge, die den Benutzer vor jeder destruktiven Aktion
(Verarbeitungsstart, endgültiges Löschen/Umbenennen) um Bestätigung bitten.
"""

from __future__ import annotations

from typing import List

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from twintag.image_processing.scanner import ScanResult
from twintag.models.image_pair import ImagePair


class OverviewDialog(QDialog):
    """Zeigt die Scan-Ergebnisse an, bevor irgendeine Datei verändert wird."""

    def __init__(self, scan_result: ScanResult, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gefundene Dateien")
        self.setMinimumWidth(360)

        layout = QVBoxLayout(self)

        already_formatted_line = ""
        if scan_result.already_formatted_pairs:
            already_formatted_line = (
                f"Bereits im Zielformat benannt: "
                f"{len(scan_result.already_formatted_pairs)}<br>"
            )

        raw_only_line = ""
        if scan_result.raw_only_count:
            raw_only_line = (
                f"Davon nur RAW (ohne JPG, Vorschau aus eingebettetem "
                f"Kamera-JPEG): {scan_result.raw_only_count}<br>"
            )

        text = (
            f"<b>Gefundene Dateien:</b><br><br>"
            f"JPG Dateien: {scan_result.jpg_count}<br>"
            f"RAW Dateien: {scan_result.raw_count}<br>"
            f"Erkannte Bilder: {scan_result.pair_count}<br>"
            f"{raw_only_line}"
            f"Nicht unterstützte Dateien: {scan_result.unsupported_count}<br>"
            f"{already_formatted_line}<br>"
            f"Bearbeitung starten?"
        )
        label = QLabel(text)
        layout.addWidget(label)

        buttons = QDialogButtonBox()
        yes_button = buttons.addButton("Ja", QDialogButtonBox.AcceptRole)
        no_button = buttons.addButton("Nein", QDialogButtonBox.RejectRole)
        yes_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class SummaryDialog(QDialog):
    """
    Zeigt vor dem endgültigen Löschen/Umbenennen eine vollständige,
    explizite Vorschau aller geplanten Änderungen an:

    - jede Datei, die gelöscht wird (JPG + zugehöriges RAW)
    - jede Datei, die umbenannt wird, mit altem UND neuem Dateinamen

    Erst nach Bestätigung dieses Dialogs werden Dateien tatsächlich
    verändert.

    `kept_pairs` muss bereits über
    `renamer.assign_ids_and_new_names()` mit vorläufigen neuen Namen
    (pair.new_stem) versehen worden sein, damit die Vorschau exakt dem
    späteren tatsächlichen Ergebnis entspricht.
    """

    def __init__(
        self,
        kept_pairs: List[ImagePair],
        deleted_pairs: List[ImagePair],
        parent=None,
        skipped_count: int = 0,
    ):
        super().__init__(parent)
        self.setWindowTitle("Zusammenfassung - Änderungen bestätigen")
        self.resize(680, 520)

        layout = QVBoxLayout(self)

        keep_count = len(kept_pairs)
        delete_count = len(deleted_pairs)

        skipped_line = ""
        if skipped_count:
            skipped_line = (
                f"<br><b>Unverändert (noch nicht bearbeitet):</b> "
                f"{skipped_count} Bilder - bleiben im Ordner liegen und "
                f"können später erneut geöffnet werden."
            )

        header = QLabel(
            f"<b>Behalten:</b> {keep_count} Bilder &nbsp;&nbsp; "
            f"<b>Löschen:</b> {delete_count} Bilder"
            f"{skipped_line}<br>"
            f"Diese Aktion löscht die unten aufgeführten Dateien "
            f"endgültig und benennt alle verbleibenden Dateien wie "
            f"unten gezeigt um."
        )
        header.setWordWrap(True)
        layout.addWidget(header)

        preview = QTextEdit()
        preview.setReadOnly(True)
        preview.setFont(QFont("monospace"))
        preview.setLineWrapMode(QTextEdit.NoWrap)
        preview.setText(self._build_preview_text(kept_pairs, deleted_pairs))
        layout.addWidget(preview, stretch=1)

        footer = QLabel("Fortfahren?")
        layout.addWidget(footer)

        buttons = QDialogButtonBox()
        yes_button = buttons.addButton("Ja", QDialogButtonBox.AcceptRole)
        no_button = buttons.addButton("Nein", QDialogButtonBox.RejectRole)
        yes_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _build_preview_text(
        kept_pairs: List[ImagePair], deleted_pairs: List[ImagePair]
    ) -> str:
        lines: List[str] = []

        if deleted_pairs:
            lines.append(f"LÖSCHEN ({len(deleted_pairs)}):")
            lines.append("-" * 60)
            for pair in deleted_pairs:
                names = " + ".join(p.name for p in pair.all_paths)
                lines.append(f"  {names}")
            lines.append("")

        if kept_pairs:
            lines.append(f"UMBENENNEN ({len(kept_pairs)}):")
            lines.append("-" * 60)
            for pair in kept_pairs:
                for old_path in pair.all_paths:
                    new_name = (pair.new_stem or "?") + old_path.suffix
                    lines.append(f"  {old_path.name}  ->  {new_name}")

        if not lines:
            lines.append("Keine Änderungen.")

        return "\n".join(lines)


class TagFilenameDialog(QDialog):
    """
    Wird EINMALIG am Ende der Bearbeitung angezeigt (nicht pro Bild),
    bevor die Zusammenfassung erscheint. Listet alle optionalen
    Tag-Typen auf, für die irgendwo mindestens ein Wert eingegeben
    wurde, und fragt pro Tag-Typ, ob dessen Werte zusätzlich in die
    Dateinamen (nach der Loknummer) übernommen werden sollen, oder ob
    sie nur in der Datenbank gespeichert werden sollen. Die Entscheidung
    gilt einheitlich für alle Bilder mit diesem Tag.
    """

    def __init__(self, tag_names: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Optionale Tags im Dateinamen?")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Für folgende optionale Tags wurden Werte eingegeben.\n"
                "Sollen sie zusätzlich in die Dateinamen übernommen "
                "werden (nach den Pflicht-Tags)? Andernfalls werden sie "
                "nur in der Datenbank gespeichert."
            )
        )

        self._checkboxes: dict[str, QCheckBox] = {}
        for tag_name in tag_names:
            checkbox = QCheckBox(f'"{tag_name}" in Dateinamen aufnehmen')
            checkbox.setChecked(False)
            layout.addWidget(checkbox)
            self._checkboxes[tag_name] = checkbox

        buttons = QDialogButtonBox()
        ok_button = buttons.addButton("OK", QDialogButtonBox.AcceptRole)
        ok_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def get_choices(self) -> dict[str, bool]:
        """Liefert für jeden angezeigten Tag, ob er in den Dateinamen soll."""
        return {name: cb.isChecked() for name, cb in self._checkboxes.items()}


class AlreadyFormattedDialog(QDialog):
    """
    Wird nach der Übersicht angezeigt, falls beim Scan Dateien gefunden
    wurden, deren Name bereits dem Zielformat YYYYMMDD_ID(...) entspricht
    (vermutlich aus einem früheren Lauf dieses Tools).

    Pro Datei kann per Häkchen entschieden werden, ob sie erneut getaggt
    werden soll (angehakt) oder unverändert übersprungen werden soll
    (nicht angehakt - Standard). Übersprungene Dateien werden weder
    bearbeitet noch umbenannt oder gelöscht; ihre bereits vergebene ID
    wird aber berücksichtigt, damit neu vergebene IDs am selben
    Aufnahmetag nahtlos daran anschließen.
    """

    def __init__(self, pairs: List[ImagePair], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bereits benannte Dateien gefunden")
        self.resize(560, 420)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                f"{len(pairs)} Datei(en) entsprechen bereits dem Zielformat "
                f"(YYYYMMDD_ID...) und wurden vermutlich in einem früheren "
                f"Lauf verarbeitet.\n\n"
                f"Häkchen setzen = Datei erneut taggen und ggf. umbenennen.\n"
                f"Kein Häkchen = Datei unverändert lassen (wird übersprungen); "
                f"neue Bilder desselben Aufnahmetags erhalten dann "
                f"anschließende IDs."
            )
        )

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)

        # Sammel-Checkbox, damit nicht jedes Häkchen einzeln gesetzt
        # werden muss (z.B. wenn ALLE Dateien erneut getaggt werden sollen).
        self.select_all_checkbox = QCheckBox("Alle auswählen (alle erneut taggen)")
        self.select_all_checkbox.setChecked(False)
        self.select_all_checkbox.toggled.connect(self._on_select_all_toggled)
        layout.addWidget(self.select_all_checkbox)

        self._checkboxes: dict[int, QCheckBox] = {}
        for pair in pairs:
            date_str = (
                pair.existing_date.strftime("%Y-%m-%d")
                if pair.existing_date
                else "?"
            )
            names = " + ".join(p.name for p in pair.all_paths)
            label = f"{names}  (Datum: {date_str}, ID: {pair.existing_id})"
            checkbox = QCheckBox(label)
            checkbox.setChecked(False)
            checkbox.toggled.connect(self._update_select_all_state)
            scroll_layout.addWidget(checkbox)
            self._checkboxes[id(pair)] = checkbox

        scroll_layout.addStretch(1)
        scroll_area.setWidget(scroll_content)
        layout.addWidget(scroll_area, stretch=1)

        buttons = QDialogButtonBox()
        ok_button = buttons.addButton("Weiter", QDialogButtonBox.AcceptRole)
        ok_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _on_select_all_toggled(self, checked: bool) -> None:
        for checkbox in self._checkboxes.values():
            checkbox.blockSignals(True)
            checkbox.setChecked(checked)
            checkbox.blockSignals(False)

    def _update_select_all_state(self) -> None:
        """Hält die Sammel-Checkbox mit dem tatsächlichen Zustand der Liste synchron."""
        all_checked = all(cb.isChecked() for cb in self._checkboxes.values())
        self.select_all_checkbox.blockSignals(True)
        self.select_all_checkbox.setChecked(all_checked)
        self.select_all_checkbox.blockSignals(False)

    def should_retag(self, pair: ImagePair) -> bool:
        """Gibt zurück, ob der Benutzer für dieses Paar 'erneut taggen' angehakt hat."""
        checkbox = self._checkboxes.get(id(pair))
        return checkbox.isChecked() if checkbox is not None else False
