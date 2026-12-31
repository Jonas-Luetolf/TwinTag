"""
Confirmation dialogs that ask the user before any destructive action
(starting processing, final delete/rename).
"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QProgressBar,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from twintag.image_processing.scanner import ScanResult
from twintag.models.image_pair import ImagePair


class OverviewDialog(QDialog):
    """Shows the scan results before any file is touched."""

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
        buttons.addButton("Nein", QDialogButtonBox.RejectRole)
        yes_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class SummaryDialog(QDialog):
    """
    Full, explicit preview of every planned change before the final
    delete/rename:

    - every file that will be deleted (JPG + matching RAW)
    - every file that will be renamed, with old AND new name

    Files are only touched after this dialog is confirmed.

    `kept_pairs` must already have preliminary new names
    (pair.new_stem) from `renamer.assign_ids_and_new_names()`, so the
    preview matches the actual later result exactly.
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
        buttons.addButton("Nein", QDialogButtonBox.RejectRole)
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

        dropped = [p for p in kept_pairs if p.drop_raw and p.has_raw]
        if dropped:
            lines.append(f"NUR JPG BEHALTEN - RAW LÖSCHEN ({len(dropped)}):")
            lines.append("-" * 60)
            lines.extend(f"  {pair.raw_path.name}" for pair in dropped)
            lines.append("")

        if kept_pairs:
            lines.append(f"UMBENENNEN ({len(kept_pairs)}):")
            lines.append("-" * 60)
            for pair in kept_pairs:
                for old_path in pair.all_paths:
                    if pair.drop_raw and old_path == pair.raw_path:
                        continue
                    new_name = (pair.new_stem or "?") + old_path.suffix
                    lines.append(f"  {old_path.name}  ->  {new_name}")

        if not lines:
            lines.append("Keine Änderungen.")

        return "\n".join(lines)


class TagFilenameDialog(QDialog):
    """
    Shown ONCE at the end of editing (not per image), before the
    summary. Lists every optional tag type that has at least one value
    entered anywhere, and asks per tag type whether its values should
    also go into filenames (after the required tags), or stay DB-only.
    The decision applies to all images with that tag.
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
        """For each shown tag, whether it should go into filenames."""
        return {name: cb.isChecked() for name, cb in self._checkboxes.items()}


class AlreadyFormattedDialog(QDialog):
    """
    Shown after the overview if the scan found files whose name
    already matches the target YYYYMMDD_ID(...) format (likely from a
    previous run of this tool).

    Per file, a checkbox decides whether to re-tag it (checked) or
    leave it untouched (unchecked - default). Skipped files are never
    edited, renamed, or deleted; their existing ID is still taken into
    account so new IDs for the same capture day continue seamlessly.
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

        # Select-all checkbox so individual checkboxes don't all need
        # to be set by hand (e.g. to re-tag EVERY file).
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
        """Keeps the select-all checkbox in sync with the actual list state."""
        all_checked = all(cb.isChecked() for cb in self._checkboxes.values())
        self.select_all_checkbox.blockSignals(True)
        self.select_all_checkbox.setChecked(all_checked)
        self.select_all_checkbox.blockSignals(False)

    def should_retag(self, pair: ImagePair) -> bool:
        """Whether the user checked 're-tag' for this pair."""
        checkbox = self._checkboxes.get(id(pair))
        return checkbox.isChecked() if checkbox is not None else False


class ProgressDialog(QDialog):
    """
    Small progress dialog for the potentially slow steps in
    EditingPanel.finish_editing()/_finalize(): resolving capture times
    (can call exiftool once per not-yet-shown image) before the
    summary can be built, and the actual delete/rename/DB-write after
    the user confirms it. Both are short, bounded, must-finish-before-
    continuing operations with no reason to let the user do anything
    else meanwhile, so (per CLAUDE.md Code-Stil "Kein Threading") this
    stays on the GUI thread and calls QApplication.processEvents() on
    every step instead of spinning up a worker thread - the bar still
    animates/paints because the loop driving it yields to Qt after
    each step. No cancel button: these steps can't be safely stopped
    partway through.
    """

    def __init__(self, label: str, total: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bitte warten...")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowCloseButtonHint)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        self._label = QLabel(label)
        layout.addWidget(self._label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, max(total, 1))
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

    def set_label(self, text: str) -> None:
        self._label.setText(text)

    def set_progress(self, value: int) -> None:
        self.progress_bar.setValue(value)
        QApplication.processEvents()
