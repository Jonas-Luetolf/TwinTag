"""
TwinTag - Haupteinstiegspunkt.

Aufruf:
    twintag --db DATABASE_PATH --folder PHOTO_FOLDER [--recursive]

Beispiel:
    twintag --db ~/twintag.db --folder /Fotos/Import
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from twintag.cli.args import parse_args
from twintag.database.database import Database
from twintag.gui.main_window import MainWindow
from twintag.gui.theme import STYLESHEET


def main(argv=None) -> int:
    args = parse_args(argv)

    db_path = args.db.expanduser()
    folder = args.folder.expanduser()

    if not folder.is_dir():
        print(f"Fehler: Ordner nicht gefunden: {folder}", file=sys.stderr)
        return 1

    app = QApplication(sys.argv[:1])
    app.setStyleSheet(STYLESHEET)

    try:
        db = Database(db_path)
    except Exception as exc:  # noqa: BLE001 - beliebiger DB-Fehler soll dem Benutzer angezeigt werden
        QMessageBox.critical(None, "Datenbankfehler", f"Datenbank konnte nicht geöffnet werden:\n{exc}")
        return 1

    window = MainWindow(db, folder, recursive=args.recursive)
    window.show()

    exit_code = app.exec()
    db.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
