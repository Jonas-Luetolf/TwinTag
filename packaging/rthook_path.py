"""
PyInstaller-Runtime-Hook: legt das Verzeichnis der gefrorenen Binary vor
den System-PATH.

Damit findet ``shutil.which("exiftool")`` (siehe
``twintag/image_processing/exif_reader.py``) ein exiftool, das die
Build-Skripte direkt neben die ausfuehrbare Datei ins Bundle gelegt
haben:

- Linux  : ``AppDir/usr/bin`` (AppRun setzt den PATH ohnehin schon)
- Windows : Installationsordner mit ``TwinTag.exe`` (zusaetzlich zur
            optionalen PATH-Eintragung durch den Installer)
- macOS  : ``TwinTag.app/Contents/MacOS`` (kein Installer, also der
            einzige Weg, das gebuendelte exiftool auffindbar zu machen)

Fehlt exiftool, aendert der Hook nur den PATH ins Leere - TwinTag faellt
dann wie gehabt auf das Dateisystem-Datum zurueck.
"""

import os
import sys

if getattr(sys, "frozen", False):
    _bindir = os.path.dirname(sys.executable)
    _parts = os.environ.get("PATH", "").split(os.pathsep)
    if _bindir and _bindir not in _parts:
        os.environ["PATH"] = os.pathsep.join([_bindir, *_parts])
