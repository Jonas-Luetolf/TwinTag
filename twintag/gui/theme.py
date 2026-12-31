"""
Dark-theme stylesheet (QSS) for the whole application.

A dark UI with rounded "pill" buttons, card-like panels (dark gray
areas with heavily rounded corners), and a mint/teal accent color for
the primary action. Applied once via QApplication.setStyleSheet()
(main.py) - every window, dialog, and widget inherits it automatically.

objectName conventions this stylesheet targets:
- QFrame#card         - card-like panel (rounded, slightly lighter
                         background than the window)
- QLabel#heading       - large, bold section heading
- QLabel#subtleLabel   - muted text, 12px (e.g. hint text)
- QLabel#rowLabel      - muted text, 14px (form row labels)
- QPushButton#primaryButton - highlighted main-action button
                               (mint/teal border, like "Datei Auswählen"
                               in the reference design)
- QPushButton#dangerButton  - button for destructive actions (delete)

The top-level QTabWidget (gui.main_window.MainWindow) is styled to
match the pill-button look (rounded QTabBar::tab, selected tab
highlighted like #primaryButton) rather than Qt's default flat tabs.
"""

# Color palette
BG = "#1b1b1f"          # window background (near-black)
CARD_BG = "#232329"     # card background (slightly lighter than BG)
CARD_BG_ALT = "#1e1e23"  # slightly different card tone (e.g. nested)
BORDER = "#3a3a40"      # default border color
BORDER_HOVER = "#5a5a62"
TEXT_PRIMARY = "#f5f5f7"
TEXT_SECONDARY = "#9a9aa2"
TEXT_MUTED = "#6a6a72"
ACCENT = "#2dd4bf"      # mint/teal accent color
ACCENT_DIM = "rgba(45, 212, 191, 40)"
DANGER = "#e5675f"
DANGER_DIM = "rgba(229, 103, 95, 40)"

STYLESHEET = f"""
/* ---------- Base ---------- */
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

/* ---------- Card panels ---------- */
QFrame#card {{
    background-color: {CARD_BG};
    border: 1px solid #2c2c32;
    border-radius: 18px;
}}

/* ---------- Buttons: default (rounded "pill" shape) ---------- */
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

/* Highlighted main-action button (mint/teal accent) */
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

/* Button for destructive actions (delete) */
QPushButton#dangerButton {{
    border: 1px solid #5a3a38;
    color: {DANGER};
}}
QPushButton#dangerButton:hover {{
    border-color: {DANGER};
    background-color: {DANGER_DIM};
}}

/* Default dialog buttons (Ja/Nein/OK/Weiter/Abbrechen) */
QDialogButtonBox QPushButton {{
    min-width: 84px;
}}

/* ---------- Top-level tabs (same pill shape as buttons) ---------- */
QTabWidget::pane {{
    border: none;
    background-color: {BG};
    top: -1px;
}}

QTabBar {{
    background: transparent;
}}

QTabBar::tab {{
    background-color: transparent;
    border: 1px solid {BORDER};
    border-radius: 18px;
    padding: 9px 22px;
    margin: 4px 4px 8px 4px;
    color: {TEXT_SECONDARY};
    font-size: 14px;
}}
QTabBar::tab:hover {{
    border-color: {BORDER_HOVER};
    color: {TEXT_PRIMARY};
}}
QTabBar::tab:selected {{
    border: 2px solid {ACCENT};
    color: {ACCENT};
    font-weight: 600;
    padding: 8px 22px;
}}

/* ---------- Input fields ---------- */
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

/* Suggestion popup (QCompleter) */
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

/* ---------- Filter sidebar (database tab) ---------- */
QTreeWidget {{
    background-color: {CARD_BG};
    border: 1px solid #2c2c32;
    border-radius: 10px;
    outline: none;
    padding: 4px;
}}
QTreeWidget::item {{
    padding: 4px 2px;
}}
QTreeWidget::indicator {{
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid {BORDER};
    background: #18181b;
}}
QTreeWidget::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}
QPushButton:checked {{
    border-color: {ACCENT};
    color: {ACCENT};
}}

/* ---------- Checkboxes ---------- */
QCheckBox {{
    background: transparent;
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

/* ---------- Progress bar (gallery thumbnail loading) ---------- */
QProgressBar {{
    background-color: #18181b;
    border: 1px solid {BORDER};
    border-radius: 9px;
    height: 18px;
    text-align: center;
    color: {TEXT_PRIMARY};
}}
QProgressBar::chunk {{
    background-color: {ACCENT};
    border-radius: 8px;
}}

/* ---------- Misc ---------- */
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
