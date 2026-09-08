"""
TwinTag - Haupteinstiegspunkt.

Aufruf (keine Argumente/Optionen mehr nötig):

    twintag

Öffnet das Startfenster (Hub), über das Datenbank und Import-Ordner
interaktiv per Datei-/Ordner-Dialog ausgewählt werden - siehe
gui.launcher_window.MainWindow.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from twintag.gui.launcher_window import MainWindow
from twintag.gui.theme import STYLESHEET


def main(argv=None) -> int:
    app = QApplication(sys.argv[:1])
    app.setStyleSheet(STYLESHEET)

    # Das Startfenster kümmert sich selbst um das Schließen seiner
    # Datenbankverbindung (siehe MainWindow.closeEvent).
    launcher = MainWindow()
    launcher.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
