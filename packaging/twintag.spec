# -*- mode: python ; coding: utf-8 -*-
"""
Gemeinsame PyInstaller-Spezifikation fuer Linux, Windows und macOS.

Aufruf (immer aus dem Projekt-Wurzelverzeichnis):

    pyinstaller packaging/twintag.spec --noconfirm

Ergebnis: ein onedir-Bundle unter ``dist/TwinTag`` (Windows / macOS) bzw.
``dist/twintag`` (Linux); auf macOS zusaetzlich das App-Bundle
``dist/TwinTag.app``. Die plattformspezifischen Skripte
(``packaging/linux/build_appimage.sh``, ``packaging/windows/build_windows.ps1``,
``packaging/macos/build_dmg.sh``) verpacken dieses Bundle anschliessend zu
AppImage, Installer bzw. DMG.
"""

import re
import sys
from pathlib import Path

# SPECPATH wird von PyInstaller im Namespace der Spec-Datei gesetzt.
ROOT = Path(SPECPATH).resolve().parent
ICONS = ROOT / "packaging" / "icons"

IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"

APP_NAME = "TwinTag" if (IS_WINDOWS or IS_MACOS) else "twintag"

# Version aus twintag/__init__.py (fuer das macOS-App-Bundle noetig).
# Nur der numerische Teil: macOS erlaubt im Info.plist kein Suffix wie "rc2".
_init_src = (ROOT / "twintag" / "__init__.py").read_text(encoding="utf-8")
_m = re.search(r'__version__\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)[^"]*"', _init_src)
if not _m:
    raise SystemExit("__version__ nicht in twintag/__init__.py gefunden")
VERSION = _m.group(1)

if IS_WINDOWS:
    ICON = ICONS / "twintag.ico"
elif IS_MACOS:
    ICON = ICONS / "twintag.icns"
    if not ICON.exists():
        ICON = ICONS / "twintag.png"
else:
    ICON = ICONS / "twintag.png"

# Qt-Module, die TwinTag nie importiert - spart mehrere hundert MB.
EXCLUDES = [
    "tkinter",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
]

a = Analysis(
    [str(ROOT / "twintag" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(ROOT / "packaging" / "rthook_path.py")],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # GUI-App: kein Konsolenfenster
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)

# Auf macOS zusaetzlich ein echtes .app-Bundle erzeugen. Das
# plattformspezifische Skript (packaging/macos/build_dmg.sh) legt danach
# optional exiftool hinein und verpackt alles in ein DMG.
if IS_MACOS:
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=str(ICON),
        bundle_identifier="com.github.jonas-luetolf.twintag",
        version=VERSION,
        info_plist={
            "CFBundleName": "TwinTag",
            "CFBundleDisplayName": "TwinTag",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.photography",
            "LSMinimumSystemVersion": "11.0",
            # App bringt kein eigenes helles/dunkles Theme mit - Dark-Theme
            # kommt komplett aus dem eigenen Stylesheet, daher egal.
            "NSRequiresAquaSystemAppearance": False,
        },
    )
