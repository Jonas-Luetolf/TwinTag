"""
TwinTag - main entry point.

Usage (no arguments/options needed):

    twintag

Opens the main window (Start/Übersicht/Bearbeiten tabs), where the
database and import folder are picked interactively via file/folder
dialogs - see gui.main_window.MainWindow.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from twintag.gui.main_window import MainWindow
from twintag.gui.theme import STYLESHEET


def main(argv=None) -> int:
    app = QApplication(sys.argv[:1])
    app.setStyleSheet(STYLESHEET)

    # The main window closes its own database connection itself (see
    # MainWindow.closeEvent).
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
