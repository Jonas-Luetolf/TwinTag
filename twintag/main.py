"""
TwinTag - Haupteinstiegspunkt.

Zwei Aufrufarten:

1. Ohne Argumente - öffnet das Startfenster (Hub), über das Datenbank
   und Import-Ordner interaktiv per Datei-/Ordner-Dialog ausgewählt
   werden. Dies ist der normale, empfohlene Weg:

       twintag

2. Mit --db und --folder - überspringt das Startfenster und öffnet
   direkt die Bearbeitung für den angegebenen Ordner (praktisch für
   Shortcuts, Skripte oder erfahrene Nutzer):

       twintag --db ~/twintag.db --folder /Fotos/Import [--recursive]
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from twintag.cli.args import parse_args
from twintag.database.database import Database
from twintag.gui.edit_window import EditWindow
from twintag.gui.launcher_window import MainWindow
from twintag.gui.theme import STYLESHEET


def main(argv=None) -> int:
    args = parse_args(argv)

    # --db und --folder müssen entweder beide oder keines von beiden
    # angegeben werden - alles andere ist eine mehrdeutige Kombination.
    if bool(args.db) != bool(args.folder):
        print(
            "Fehler: --db und --folder müssen zusammen angegeben werden "
            "(oder beide weggelassen werden, um das Startfenster zu öffnen).",
            file=sys.stderr,
        )
        return 1

    app = QApplication(sys.argv[:1])
    app.setStyleSheet(STYLESHEET)

    if args.db and args.folder:
        # Direkter Modus: Startfenster überspringen, sofort bearbeiten.
        db_path = args.db.expanduser()
        folder = args.folder.expanduser()

        if not folder.is_dir():
            print(f"Fehler: Ordner nicht gefunden: {folder}", file=sys.stderr)
            return 1

        try:
            db = Database(db_path)
        except Exception as exc:  # noqa: BLE001 - jeder DB-Fehler soll angezeigt werden
            QMessageBox.critical(
                None, "Datenbankfehler", f"Datenbank konnte nicht geöffnet werden:\n{exc}"
            )
            return 1

        window = EditWindow(db, folder, recursive=args.recursive)
        window.show()

        exit_code = app.exec()
        db.close()
        return exit_code

    # Normalfall: Startfenster (Hub) öffnen, in dem Datenbank und Ordner
    # interaktiv ausgewählt werden. Das Startfenster kümmert sich selbst
    # um das Schließen seiner Datenbankverbindung (siehe closeEvent).
    launcher = MainWindow()
    launcher.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
