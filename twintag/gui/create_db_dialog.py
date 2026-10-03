"""
Dialog for creating (or extending) a TwinTag database directly from
the GUI. Asks for a database path and any number of tags (with
required/optional setting) and creates the database with those tags.

Used by gui.launcher_window.MainWindow: on success, the new database
becomes the active one automatically (see MainWindow._apply_new_database).
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from twintag.database.database import Database


class _TagRow(QWidget):
    """One row in the tag editor: name field + required checkbox + remove button."""

    def __init__(self, on_remove, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Tag-Name, z.B. Loktyp")
        layout.addWidget(self.name_edit, stretch=1)

        self.required_checkbox = QCheckBox("Pflicht")
        layout.addWidget(self.required_checkbox)

        remove_button = QPushButton("X")
        remove_button.setFixedWidth(32)
        remove_button.setStyleSheet("padding: 4px;")
        remove_button.setToolTip("Diesen Tag wieder entfernen")
        remove_button.clicked.connect(lambda: on_remove(self))
        layout.addWidget(remove_button)


class CreateDatabaseDialog(QDialog):
    """
    Dialog: pick a path for a (new or existing) database and define
    any number of tags with required/optional settings.

    After a successful "Erstellen", `self.created_db` (an already-open
    Database instance) and `self.created_db_path` are available.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Neue Datenbank erstellen")
        self.resize(560, 520)

        self.created_db: Optional[Database] = None
        self.created_db_path: Optional[Path] = None

        self._tag_rows: List[_TagRow] = []

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(
            "Legt eine neue SQLite-Datenbank an (oder ergänzt eine "
            "bestehende um weitere Tags) und definiert, welche Tags zur "
            "Verfügung stehen sollen."
        ))

        # --- Path picker -------------------------------------------------
        layout.addWidget(QLabel("Datenbankpfad:"))
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit(str(Path.home() / "twintag.db"))
        path_row.addWidget(self.path_edit, stretch=1)
        browse_button = QPushButton("Durchsuchen...")
        browse_button.clicked.connect(self._browse_path)
        path_row.addWidget(browse_button)
        layout.addLayout(path_row)

        # --- Tag editor ----------------------------------------------------
        layout.addWidget(QLabel(
            "Tags (Reihenfolge bestimmt die Reihenfolge im Dateinamen):"
        ))

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        self._rows_container = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.addStretch(1)
        scroll_area.setWidget(self._rows_container)
        layout.addWidget(scroll_area, stretch=1)

        add_tag_button = QPushButton("+ Tag hinzuf\u00fcgen")
        add_tag_button.clicked.connect(lambda: self._add_tag_row())
        layout.addWidget(add_tag_button)

        # Start with two rows so the dialog doesn't look empty.
        self._add_tag_row()
        self._add_tag_row()

        # --- Buttons -------------------------------------------------------
        buttons = QDialogButtonBox()
        create_button = buttons.addButton("Erstellen", QDialogButtonBox.AcceptRole)
        create_button.setObjectName("primaryButton")
        buttons.addButton("Abbrechen", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self._on_create_clicked)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ------------------------------------------------------------------ #
    # Managing tag rows
    # ------------------------------------------------------------------ #

    def _add_tag_row(self) -> None:
        row = _TagRow(on_remove=self._remove_tag_row)
        self._tag_rows.append(row)
        # insert before the trailing stretch
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)

    def _remove_tag_row(self, row: _TagRow) -> None:
        self._tag_rows.remove(row)
        row.setParent(None)
        row.deleteLater()

    def _collect_tags(self) -> List[Tuple[str, bool]]:
        """Reads all filled-in rows (rows with an empty name are skipped)."""
        tags: List[Tuple[str, bool]] = []
        for row in self._tag_rows:
            name = row.name_edit.text().strip()
            if not name:
                continue
            tags.append((name, row.required_checkbox.isChecked()))
        return tags

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #

    def _browse_path(self) -> None:
        path_str, _filter = QFileDialog.getSaveFileName(
            self,
            "Datenbankpfad w\u00e4hlen",
            self.path_edit.text() or str(Path.home() / "twintag.db"),
            "SQLite-Datenbank (*.db *.sqlite);;Alle Dateien (*)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if path_str:
            self.path_edit.setText(path_str)

    def _on_create_clicked(self) -> None:
        path_str = self.path_edit.text().strip()
        if not path_str:
            QMessageBox.warning(self, "Kein Pfad", "Bitte einen Datenbankpfad angeben.")
            return

        tags = self._collect_tags()

        names = [name for name, _ in tags]
        duplicates = {name for name in names if names.count(name) > 1}
        if duplicates:
            QMessageBox.warning(
                self,
                "Doppelte Tag-Namen",
                f"Folgende Tag-Namen sind mehrfach vergeben: "
                f"{', '.join(sorted(duplicates))}. Bitte eindeutige Namen verwenden.",
            )
            return

        db_path = Path(path_str).expanduser()
        try:
            db = Database(db_path)
        except Exception as exc:  # noqa: BLE001 - show any DB error to the user
            QMessageBox.critical(
                self, "Datenbankfehler", f"Datenbank konnte nicht angelegt werden:\n{exc}"
            )
            return

        for name, required in tags:
            db.define_tag(name, required=required)

        self.created_db = db
        self.created_db_path = db_path
        self.accept()
