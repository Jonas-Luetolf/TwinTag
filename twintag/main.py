"""
TwinTag - main entry point.

Usage (no arguments/options needed):

    twintag

Opens the launcher hub window, where the database and import folder
are picked interactively via file/folder dialogs - see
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

    # The launcher window closes its own database connection itself
    # (see MainWindow.closeEvent).
    launcher = MainWindow()
    launcher.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
