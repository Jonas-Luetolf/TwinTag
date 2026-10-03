"""
Dark-Theme-Stylesheet (QSS) für die gesamte Anwendung.

Angelehnt an ein dunkles UI mit abgerundeten "Pill"-Buttons, kartenartigen
Panels (dunkelgraue Flächen mit stark abgerundeten Ecken) und einer
Mint/Teal-Akzentfarbe für die primäre Aktion. Wird einmalig über
QApplication.setStyleSheet() auf die gesamte App angewendet (main.py) -
alle Fenster, Dialoge und Widgets erben davon automatisch.

Verwendete objectName-Konventionen, die dieses Stylesheet gezielt anspricht:
- QFrame#card         - kartenartiges Panel (abgerundet, leicht hellerer
                         Hintergrund als das Fenster)
- QLabel#heading       - große, fette Abschnittsüberschrift
- QLabel#subtleLabel   - gedämpfter Text, 12px (z.B. Hinweistexte)
- QLabel#rowLabel      - gedämpfter Text, 14px (Formular-Zeilenbeschriftungen)
- QPushButton#primaryButton - hervorgehobener Haupt-Aktions-Button
                               (Mint/Teal-Rahmen, wie "Datei Auswählen"
                               im Referenz-Design)
- QPushButton#dangerButton  - Button für destruktive Aktionen (löschen)
"""

# Farbpalette
BG = "#1b1b1f"          # Fensterhintergrund (fast schwarz)
CARD_BG = "#232329"     # Kartenhintergrund (etwas heller als BG)
CARD_BG_ALT = "#1e1e23"  # leicht abweichender Kartenton (z.B. verschachtelt)
BORDER = "#3a3a40"      # Standard-Rahmenfarbe
BORDER_HOVER = "#5a5a62"
TEXT_PRIMARY = "#f5f5f7"
TEXT_SECONDARY = "#9a9aa2"
TEXT_MUTED = "#6a6a72"
ACCENT = "#2dd4bf"      # Mint/Teal-Akzentfarbe
ACCENT_DIM = "rgba(45, 212, 191, 40)"
DANGER = "#e5675f"
DANGER_DIM = "rgba(229, 103, 95, 40)"

STYLESHEET = f"""
/* ---------- Grundgerüst ---------- */
QMainWindow, QDialog, QWidget {{
    background-color: {BG};
    color: {TEXT_PRIMARY};
    font-family: "Segoe UI", "SF Pro Text", "Ubuntu", sans-serif;
    font-size: 14px;
}}

QLabel {{
    color: {TEXT_PRIMARY};
    background: transparent;
}}

QLabel#heading {{
    font-size: 22px;
    font-weight: 800;
    color: {TEXT_PRIMARY};
    padding-bottom: 4px;
}}

QLabel#subtleLabel {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
}}

QLabel#rowLabel {{
    color: {TEXT_SECONDARY};
    font-size: 14px;
}}

/* ---------- Karten-Panels ---------- */
QFrame#card {{
    background-color: {CARD_BG};
    border: 1px solid #2c2c32;
    border-radius: 18px;
}}

/* ---------- Buttons: Standard (abgerundete "Pill"-Form) ---------- */
QPushButton {{
    background-color: transparent;
    border: 1px solid {BORDER};
    border-radius: 18px;
    padding: 9px 22px;
    color: {TEXT_SECONDARY};
    font-size: 14px;
}}
QPushButton:hover {{
    border-color: {BORDER_HOVER};
    color: {TEXT_PRIMARY};
}}
QPushButton:pressed {{
    background-color: #2a2a30;
}}
QPushButton:disabled {{
    color: {TEXT_MUTED};
    border-color: #2c2c32;
}}

/* Hervorgehobener Haupt-Button (Mint/Teal-Akzent) */
QPushButton#primaryButton {{
    border: 2px solid {ACCENT};
    color: {ACCENT};
    font-weight: 600;
    padding: 8px 22px;
}}
QPushButton#primaryButton:hover {{
    background-color: {ACCENT_DIM};
}}
QPushButton#primaryButton:pressed {{
    background-color: rgba(45, 212, 191, 70);
}}

/* Button für destruktive Aktionen (löschen) */
QPushButton#dangerButton {{
    border: 1px solid #5a3a38;
    color: {DANGER};
}}
QPushButton#dangerButton:hover {{
    border-color: {DANGER};
    background-color: {DANGER_DIM};
}}

/* Dialog-Standardbuttons (Ja/Nein/OK/Weiter/Abbrechen) */
QDialogButtonBox QPushButton {{
    min-width: 84px;
}}

/* ---------- Eingabefelder ---------- */
QLineEdit, QComboBox, QTextEdit {{
    background-color: #18181b;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px 12px;
    color: {TEXT_PRIMARY};
    selection-background-color: {ACCENT};
    selection-color: #0a0a0a;
}}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled {{
    color: {TEXT_MUTED};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

/* Vorschlags-Popup (QCompleter) */
QListView {{
    background-color: #1e1e23;
    border: 1px solid {BORDER};
    border-radius: 8px;
    color: {TEXT_PRIMARY};
    outline: none;
    padding: 4px;
}}
QListView::item {{
    padding: 6px 8px;
    border-radius: 6px;
}}
QListView::item:selected {{
    background-color: {ACCENT_DIM};
    color: {ACCENT};
}}

/* ---------- Checkboxen ---------- */
QCheckBox {{
    color: {TEXT_PRIMARY};
    spacing: 10px;
}}
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid {BORDER};
    background: #18181b;
}}
QCheckBox::indicator:hover {{
    border-color: {ACCENT};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}

/* ---------- Sonstiges ---------- */
QStatusBar {{
    background: {BG};
    color: {TEXT_SECONDARY};
    border-top: 1px solid #2c2c32;
}}

QScrollArea {{
    border: none;
    background: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {BORDER_HOVER};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QToolTip {{
    background-color: #1e1e23;
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px;
}}

QMessageBox {{
    background-color: {BG};
}}
"""
