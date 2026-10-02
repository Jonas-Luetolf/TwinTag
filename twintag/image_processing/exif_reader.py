"""
Liest die Aufnahmezeit eines Bildes aus und extrahiert bei Bedarf das in
einer RAW-Datei eingebettete Vorschaubild (für die Anzeige eines RAW
ohne zugehöriges JPG in ImageViewer - siehe extract_embedded_preview()).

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
import sys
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

# Reihenfolge, in der nach einem eingebetteten Vorschaubild gesucht wird.
# PreviewImage ist bei CR2/CR3/ARW praktisch immer vorhanden (oft nahe
# Vollauflösung, vom Kamerahersteller selbst gerendert - JPEG-Engine der
# Kamera, nicht 1:1 identisch mit einem eigenen RAW-Konverter, aber für
# eine Vorschau beim Taggen völlig ausreichend). ThumbnailImage ist der
# Fallback, falls eine Datei ausnahmsweise kein PreviewImage enthält.
_EMBEDDED_PREVIEW_TAGS = ["PreviewImage", "ThumbnailImage"]

# JPEG-Dateien beginnen immer mit diesem Byte-Marker (SOI) - dient hier
# als Plausibilitätsprüfung, dass exiftool tatsächlich Bilddaten und
# nicht z.B. eine leere/fehlerhafte Ausgabe geliefert hat.
_JPEG_MAGIC = b"\xff\xd8"

# Wird einmalig ermittelt, ob exiftool überhaupt verfügbar ist.
_EXIFTOOL_AVAILABLE: Optional[bool] = None

# Unter Windows ist exiftool.exe eine Konsolenanwendung - ohne
# CREATE_NO_WINDOW blitzt bei jedem Aufruf kurz ein eigenes
# Konsolenfenster auf, weil TwinTag selbst keine eigene Konsole hat
# (PyInstaller-Build mit console=False). Auf anderen Plattformen gibt
# es das Flag nicht, daher steht der Zugriff in einem reinen
# Windows-Zweig.
_SUBPROCESS_KWARGS: dict = {}
if sys.platform == "win32":
    _SUBPROCESS_KWARGS["creationflags"] = subprocess.CREATE_NO_WINDOW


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
            **_SUBPROCESS_KWARGS,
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


def extract_embedded_preview(raw_path: Path) -> Optional[bytes]:
    """
    Liest das größte eingebettete Vorschaubild aus einer RAW-Datei
    (siehe _EMBEDDED_PREVIEW_TAGS) und gibt dessen rohe JPEG-Bytes
    zurück - ausschließlich im Speicher, es wird keine temporäre Datei
    angelegt. Aufrufer (ImageViewer) laden die Bytes direkt in ein
    QPixmap und verwerfen sie danach wieder.

    Gibt None zurück, falls exiftool fehlt, fehlschlägt, oder die Datei
    keines der bekannten Vorschaubild-Tags enthält - der Aufrufer zeigt
    in diesem Fall einen Hinweistext statt einer Vorschau.
    """
    if not exiftool_available():
        return None
    for tag in _EMBEDDED_PREVIEW_TAGS:
        try:
            result = subprocess.run(
                ["exiftool", "-b", f"-{tag}", str(raw_path)],
                capture_output=True,
                timeout=15,
                check=False,
                **_SUBPROCESS_KWARGS,
            )
        except (subprocess.SubprocessError, OSError):
            return None
        if result.returncode == 0 and result.stdout.startswith(_JPEG_MAGIC):
            return result.stdout
    return None


def get_capture_datetime(image_path: Path) -> Tuple[datetime, str]:
    """
    Ermittelt die Aufnahmezeit eines Bildes (JPG oder RAW).

    Rückgabe: (datetime, source) wobei source "exif" oder "filesystem" ist.
    """
    exif_dt = _read_exif_datetime(image_path)
    if exif_dt is not None:
        return exif_dt, "exif"
    return _file_creation_datetime(image_path), "filesystem"
