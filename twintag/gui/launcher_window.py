"""
Startfenster (Launcher-Hub) der Anwendung.

Dies ist das eigentliche "Hauptfenster", das beim Start von TwinTag ohne
Kommandozeilenargumente erscheint. Es fragt, was man tun möchte, und
öffnet für jede Aktion ein eigenes Fenster:

- "Datenbank auswählen": öffnet/erstellt eine SQLite-Datenbankdatei
  (über einen Datei-Dialog), ohne Tags zu definieren.
- "Neue Datenbank erstellen...": öffnet einen Dialog zum Anlegen einer
  neuen (oder Ergänzen einer bestehenden) Datenbank inkl. Tag-Definition
  (Pflicht/Optional) - das grafische Äquivalent zum separaten
  twintag-setup-Kommandozeilenskript. Wird nach dem Erstellen
  automatisch als aktive Datenbank übernommen.
- "Ordner importieren": öffnet einen Ordner-Auswahl-Dialog und startet
  danach die gewohnte Bearbeitung (siehe gui.edit_window.EditWindow) für
  diesen Ordner mit der aktuell ausgewählten Datenbank.

Dieses Fenster bleibt während der gesamten Anwendungslaufzeit offen und
dient als Ausgangspunkt - auch während bereits ein oder mehrere
EditWindow-Fenster geöffnet sind (mehrere Ordner können so nacheinander
oder parallel importiert werden, ohne TwinTag neu zu starten).

Erweiterbarkeit: Dieses Fenster ist bewusst als Hub mit mehreren
Karten/Aktionen aufgebaut, damit sich hier später leicht weitere
Funktionen ergänzen lassen, ohne den Ablauf umzubauen, zum Beispiel:
- "Fotos durchsuchen/anzeigen" (Suche/Statistik über bereits erfasste
  Fotos, siehe Database.get_all_photos())
Diese Funktion ist aktuell NICHT implementiert, nur die Struktur ist
darauf vorbereitet (siehe Kommentare in _build_ui).
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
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
    """Startfenster/Hub: Datenbank wählen, Ordner importieren."""

    def __init__(self):
        super().__init__()
        self.db: Optional[Database] = None
        self.db_path: Optional[Path] = None

        # Referenzen auf geöffnete EditWindow-Instanzen müssen gehalten
        # werden, sonst würde Python/Qt sie vorzeitig einsammeln (garbage
        # collection), obwohl sie noch sichtbar sind.
        self._edit_windows: List[EditWindow] = []

        self.setWindowTitle("TwinTag")
        self.resize(560, 480)
        self._build_ui()

    # ------------------------------------------------------------------ #
    # UI-Aufbau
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

        # --- Karte: Datenbank ---------------------------------------------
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

        # --- Karte: Aktionen ------------------------------------------------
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

        # Platz für spätere Erweiterung, z.B. ein Button
        # "Fotos durchsuchen/anzeigen" (Suche/Statistik über
        # Database.get_all_photos()) könnte hier ergänzt werden, sobald
        # eine Datenbank ausgewählt ist.

        layout.addWidget(actions_card)
        layout.addStretch(1)

        self.setCentralWidget(central)

    # ------------------------------------------------------------------ #
    # Aktionen
    # ------------------------------------------------------------------ #

    def select_database(self) -> None:
        """
        Öffnet einen Datei-Dialog zur Auswahl einer bestehenden oder
        neuen SQLite-Datenbankdatei. Ein "Speichern unter"-Dialog wird
        bewusst verwendet, da er sowohl das Anklicken einer bestehenden
        Datei als auch die Eingabe eines neuen Dateinamens erlaubt -
        beides wird hier unterstützt (Database() legt die Datei bei
        Bedarf automatisch an, allerdings OHNE Tags - für eine neue
        Datenbank mit Tag-Definition siehe "Neue Datenbank erstellen...").
        """
        path_str, _filter = QFileDialog.getSaveFileName(
            self,
            "Datenbank ausw\u00e4hlen oder neu anlegen",
            str(Path.home() / "twintag.db"),
            "SQLite-Datenbank (*.db);;Alle Dateien (*)",
            options=QFileDialog.DontConfirmOverwrite,
        )
        if not path_str:
            return

        new_db_path = Path(path_str)
        try:
            new_db = Database(new_db_path)
        except Exception as exc:  # noqa: BLE001 - jeder DB-Fehler soll angezeigt werden
            QMessageBox.critical(
                self,
                "Datenbankfehler",
                f"Datenbank konnte nicht ge\u00f6ffnet werden:\n{exc}",
            )
            return

        self._apply_new_database(new_db, new_db_path)

    def create_database(self) -> None:
        """
        Öffnet den Dialog zum Erstellen einer neuen Datenbank inkl.
        Tag-Definition (GUI-Äquivalent zu twintag-setup). Bei Erfolg
        wird die neu erstellte Datenbank automatisch als aktive
        Datenbank übernommen.
        """
        dialog = CreateDatabaseDialog(self)
        if dialog.exec() != CreateDatabaseDialog.Accepted:
            return
        if dialog.created_db is not None and dialog.created_db_path is not None:
            self._apply_new_database(dialog.created_db, dialog.created_db_path)

    def _apply_new_database(self, new_db: Database, new_db_path: Path) -> None:
        """Übernimmt eine (neu geöffnete/erstellte) Datenbank als aktive Datenbank."""
        # Alte Verbindung (falls vorhanden) sauber schließen, bevor die
        # neue übernommen wird.
        if self.db is not None and self.db is not new_db:
            self.db.close()

        self.db = new_db
        self.db_path = new_db_path
        self.db_path_label.setText(str(new_db_path))
        self.db_path_label.setObjectName("")
        # Qt wendet Style-Änderungen über objectName nicht automatisch neu an -
        # ohne unpolish/polish würde die alte (gedämpfte) Farbe bestehen bleiben.
        self.db_path_label.style().unpolish(self.db_path_label)
        self.db_path_label.style().polish(self.db_path_label)

        self.import_button.setEnabled(True)
        self.import_button.setToolTip("")

    def import_folder(self) -> None:
        """Öffnet einen Ordner-Dialog und startet danach ein EditWindow dafür."""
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

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt-Namenskonvention)
        if self.db is not None:
            self.db.close()
        super().closeEvent(event)
