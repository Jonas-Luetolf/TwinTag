"""
Liest die Aufnahmezeit eines Bildes aus.

Primär wird das Kommandozeilen-Tool `exiftool` verwendet. Da nicht jede
Kamera/App das Feld DateTimeOriginal befüllt, werden mehrere gängige
EXIF-Zeitfelder der Reihe nach probiert (siehe _EXIF_DATE_TAGS). Ist
exiftool nicht installiert, nicht im PATH, oder liefert keines dieser
Felder eine gültige Zeit, wird als Fallback das Dateierstellungsdatum
des Dateisystems verwendet.

Die Zeit wird ausschließlich für Sortierung und Datumsbestimmung benutzt.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

# Reihenfolge, in der EXIF-Zeitfelder probiert werden. DateTimeOriginal
# ist der eigentliche Aufnahmezeitpunkt (Kameraauslösung) und hat daher
# Vorrang. CreateDate wird von manchen Kameras/Smartphones stattdessen
# oder zusätzlich befüllt. ModifyDate ist der unzuverlässigste Fallback
# (kann durch Software-Bearbeitung verändert worden sein), aber immer
# noch besser als das Dateisystem-Datum.
_EXIF_DATE_TAGS = ["DateTimeOriginal", "CreateDate", "ModifyDate"]

# Manche Kameras schreiben bei fehlender Zeitinformation Nullen statt
# das Feld leer zu lassen - das zählt als "kein gültiger Wert".
_INVALID_EXIF_VALUES = {"", "0000-00-00 00:00:00", "-", ":  :     :  :"}

# Wird einmalig ermittelt, ob exiftool überhaupt verfügbar ist.
_EXIFTOOL_AVAILABLE: Optional[bool] = None


def exiftool_available() -> bool:
    """Prüft (mit Caching), ob das exiftool-Kommando im PATH gefunden wird."""
    global _EXIFTOOL_AVAILABLE
    if _EXIFTOOL_AVAILABLE is None:
        _EXIFTOOL_AVAILABLE = shutil.which("exiftool") is not None
    return _EXIFTOOL_AVAILABLE


def _read_exif_datetime(image_path: Path) -> Optional[datetime]:
    """
    Fragt exiftool nach den in _EXIF_DATE_TAGS gelisteten Zeitfeldern
    (in dieser Reihenfolge, ein einziger Aufruf) und gibt den ersten
    gültigen Treffer zurück. None, falls exiftool fehlt, fehlschlägt,
    oder keines der Felder eine gültige Zeit enthält.

    Funktioniert für JPG genauso wie für RAW-Dateien (CR2/CR3/ARW) -
    exiftool liest EXIF-Zeitfelder aus beiden Formaten.
    """
    if not exiftool_available():
        return None
    try:
        result = subprocess.run(
            [
                "exiftool",
                *[f"-{tag}" for tag in _EXIF_DATE_TAGS],
                "-s3",  # nur die reinen Werte ausgeben, ohne Feldnamen
                "-d", "%Y-%m-%d %H:%M:%S",
                str(image_path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (subprocess.SubprocessError, OSError):
        return None

    # -s3 gibt pro angefragtem Tag eine Zeile aus (leer, falls das Feld
    # in der Datei nicht existiert), in der Reihenfolge der Anfrage.
    lines = result.stdout.splitlines()
    for line in lines:
        value = line.strip()
        if value in _INVALID_EXIF_VALUES:
            continue
        try:
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _file_creation_datetime(path: Path) -> datetime:
    """
    Bestes verfügbares Dateierstellungsdatum als Fallback.

    Unter Windows liefert st_ctime das tatsächliche Erstellungsdatum.
    Unter macOS steht st_birthtime zur Verfügung. Unter Linux gibt es
    kein zuverlässiges Erstellungsdatum im Dateisystem, daher wird dort
    ersatzweise die letzte Änderungszeit (st_mtime) verwendet.
    """
    stat = path.stat()
    timestamp = getattr(stat, "st_birthtime", None)
    if timestamp is None:
        timestamp = stat.st_ctime if hasattr(stat, "st_ctime") else stat.st_mtime
    try:
        return datetime.fromtimestamp(timestamp)
    except (OverflowError, OSError, ValueError):
        return datetime.fromtimestamp(stat.st_mtime)


def get_capture_datetime(image_path: Path) -> Tuple[datetime, str]:
    """
    Ermittelt die Aufnahmezeit eines Bildes (JPG oder RAW).

    Rückgabe: (datetime, source) wobei source "exif" oder "filesystem" ist.
    """
    exif_dt = _read_exif_datetime(image_path)
    if exif_dt is not None:
        return exif_dt, "exif"
    return _file_creation_datetime(image_path), "filesystem"
