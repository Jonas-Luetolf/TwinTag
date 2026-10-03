"""
Launcher hub window.

This is the actual "main window" shown when TwinTag starts with no
command-line arguments. It asks what to do and opens a dedicated
window per action:

- "Datenbank auswählen": opens an existing SQLite database file
  (via an "open file" dialog), without defining tags.
- "Neue Datenbank erstellen...": opens a dialog to create a new (or
  extend an existing) database including tag definitions
  (required/optional). Becomes the active database automatically.
- "Ordner importieren": opens a folder picker and starts the usual
  editing flow (see gui.edit_window.EditWindow) for that folder with
  the currently selected database.

Stays open for the whole app lifetime as the starting point - even
while one or more EditWindow instances are open (so multiple folders
can be imported one after another, or in parallel, without restarting
TwinTag).

Extensibility: built deliberately as a hub with several cards/actions,
so more features can be added later without reworking the flow, e.g.:
- "Fotos durchsuchen/anzeigen" (search/stats over already-processed
  photos, see Database.get_all_photos())
Not implemented yet - only the structure is prepared for it (see
comments in _build_ui).
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twintag.database.database import Database
from twintag.gui.create_db_dialog import CreateDatabaseDialog
from twintag.gui.edit_window import EditWindow


class MainWindow(QMainWindow):
    """Launcher hub: pick a database, import a folder."""

    def __init__(self):
        super().__init__()
        self.db: Optional[Database] = None
        self.db_path: Optional[Path] = None

        # Open EditWindow instances must be kept referenced, otherwise
        # Python/Qt could garbage-collect them while still visible.
        self._edit_windows: List[EditWindow] = []

        self.setWindowTitle("TwinTag")
        self.resize(560, 480)
        self._build_ui()

    # ------------------------------------------------------------------ #
    # UI setup
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(18)

        heading = QLabel("TwinTag")
        heading.setObjectName("heading")
        heading.setStyleSheet("font-size: 30px;")
        layout.addWidget(heading)

        subtitle = QLabel(
            "Fotos sortieren, taggen und umbenennen - JPG+RAW-Paare mit "
            "frei definierbaren Tags."
        )
        subtitle.setObjectName("subtleLabel")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # --- Card: database ------------------------------------------------
        db_card = QFrame()
        db_card.setObjectName("card")
        db_card_layout = QVBoxLayout(db_card)
        db_card_layout.setContentsMargins(22, 20, 22, 20)
        db_card_layout.setSpacing(12)

        db_heading = QLabel("Datenbank")
        db_heading.setObjectName("heading")
        db_card_layout.addWidget(db_heading)

        self.db_path_label = QLabel("Keine Datenbank ausgewählt.")
        self.db_path_label.setObjectName("subtleLabel")
        self.db_path_label.setWordWrap(True)
        db_card_layout.addWidget(self.db_path_label)

        self.select_db_button = QPushButton("Datenbank ausw\u00e4hlen")
        self.select_db_button.setObjectName("primaryButton")
        self.select_db_button.clicked.connect(self.select_database)
        db_card_layout.addWidget(self.select_db_button)

        self.create_db_button = QPushButton("Neue Datenbank erstellen...")
        self.create_db_button.setToolTip(
            "Öffnet einen Dialog zum Anlegen einer neuen Datenbank inkl. "
            "Tag-Definition (Pflicht/Optional) - wird danach automatisch "
            "als aktive Datenbank übernommen."
        )
        self.create_db_button.clicked.connect(self.create_database)
        db_card_layout.addWidget(self.create_db_button)

        layout.addWidget(db_card)

        # --- Card: actions --------------------------------------------------
        actions_card = QFrame()
        actions_card.setObjectName("card")
        actions_card_layout = QVBoxLayout(actions_card)
        actions_card_layout.setContentsMargins(22, 20, 22, 20)
        actions_card_layout.setSpacing(12)

        actions_heading = QLabel("Aktionen")
        actions_heading.setObjectName("heading")
        actions_card_layout.addWidget(actions_heading)

        self.recursive_checkbox = QCheckBox("Unterordner mit einbeziehen")
        actions_card_layout.addWidget(self.recursive_checkbox)

        self.import_button = QPushButton("Ordner importieren...")
        self.import_button.setEnabled(False)
        self.import_button.setToolTip("Zuerst eine Datenbank auswählen.")
        self.import_button.clicked.connect(self.import_folder)
        actions_card_layout.addWidget(self.import_button)

        # Room for a future button, e.g. "Fotos durchsuchen/anzeigen"
        # (search/stats via Database.get_all_photos()), once a
        # database is selected.

        layout.addWidget(actions_card)
        layout.addStretch(1)

        self.setCentralWidget(central)

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #

    def select_database(self) -> None:
        """
        Opens an "open file" dialog to pick an existing SQLite database.
        Deliberately NOT a "save as" dialog: a new database can only be
        created via "Neue Datenbank erstellen..." (which also defines
        tags). Picking a non-existent file here still creates it via
        Database() - just without any tags.
        """
        path_str, _filter = QFileDialog.getOpenFileName(
            self,
            "Datenbank \u00f6ffnen",
            str(Path.home()),
            "SQLite-Datenbank (*.db *.sqlite);;Alle Dateien (*)",
        )
        if not path_str:
            return

        new_db_path = Path(path_str)
        try:
            new_db = Database(new_db_path)
        except Exception as exc:  # noqa: BLE001 - show any DB error to the user
            QMessageBox.critical(
                self,
                "Datenbankfehler",
                f"Datenbank konnte nicht ge\u00f6ffnet werden:\n{exc}",
            )
            return

        self._apply_new_database(new_db, new_db_path)

    def create_database(self) -> None:
        """
        Opens the dialog for creating a new database including tag
        definitions. On success, the new database becomes the active
        one automatically.
        """
        dialog = CreateDatabaseDialog(self)
        if dialog.exec() != CreateDatabaseDialog.Accepted:
            return
        if dialog.created_db is not None and dialog.created_db_path is not None:
            self._apply_new_database(dialog.created_db, dialog.created_db_path)

    def _apply_new_database(self, new_db: Database, new_db_path: Path) -> None:
        """Makes a (newly opened/created) database the active one."""
        # Close the old connection (if any) cleanly before switching.
        if self.db is not None and self.db is not new_db:
            self.db.close()

        self.db = new_db
        self.db_path = new_db_path
        self.db_path_label.setText(str(new_db_path))
        self.db_path_label.setObjectName("")
        # Qt doesn't re-apply styles for an objectName change on its
        # own - without unpolish/polish the old (muted) color would stick.
        self.db_path_label.style().unpolish(self.db_path_label)
        self.db_path_label.style().polish(self.db_path_label)

        self.import_button.setEnabled(True)
        self.import_button.setToolTip("")

    def import_folder(self) -> None:
        """Opens a folder picker and starts an EditWindow for it."""
        if self.db is None:
            QMessageBox.information(
                self, "Keine Datenbank", "Bitte zuerst eine Datenbank ausw\u00e4hlen."
            )
            return

        folder_str = QFileDialog.getExistingDirectory(
            self, "Ordner zum Importieren ausw\u00e4hlen", str(Path.home())
        )
        if not folder_str:
            return

        folder = Path(folder_str)
        recursive = self.recursive_checkbox.isChecked()

        edit_window = EditWindow(self.db, folder, recursive=recursive)
        self._edit_windows.append(edit_window)
        edit_window.show()

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming convention)
        if self.db is not None:
            self.db.close()
        super().closeEvent(event)
