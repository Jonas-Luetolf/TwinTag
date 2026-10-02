"""
Durchsucht einen Importordner nach JPG- und RAW-Dateien und führt sie
über den identischen Dateinamen (ohne Endung) zu ImagePair-Objekten
zusammen. Unterstützt werden JPG+RAW-Paare, einzelne JPGs UND einzelne
RAWs (z.B. weil zur betreffenden Aufnahme kein JPG existiert oder es
separat gelöscht wurde) - ein ImagePair hat also immer mindestens einen
der beiden Pfade gesetzt, nie beide leer.

Wichtig: Die Zuordnung erfolgt AUSSCHLIESSLICH über den Dateinamen ohne
Endung, innerhalb desselben Verzeichnisses. Es findet keine zusätzliche
Prüfung über EXIF-Zeit, Dateigröße o.ä. statt.

Zusätzlich erkennt der Scanner Dateien, deren Name bereits dem
Zielformat `YYYYMMDD_ID(...)` entspricht (also vermutlich von einem
früheren Lauf dieses Tools stammen). Diese werden separat markiert, damit
der Benutzer vor der Bearbeitung entscheiden kann, ob sie erneut getaggt
oder unverändert übersprungen werden sollen (siehe gui.dialogs.AlreadyFormattedDialog).

Die EXIF-Aufnahmezeit wird hier BEWUSST NICHT gelesen - das würde pro
Bild einen eigenen exiftool-Prozessstart bedeuten und bei ein paar
hundert Bildern in einem Importordner spürbar lange dauern, bevor der
Benutzer überhaupt mit dem Taggen anfangen kann. Stattdessen wird die
Aufnahmezeit erst bei Bedarf nachgeladen (siehe
models.image_pair.ImagePair.ensure_capture_datetime, aufgerufen beim
Anzeigen eines Bildes bzw. spätestens bei der finalen ID-Vergabe in
renamer.assign_ids_and_new_names - ID und Dateiname werden ohnehin erst
am Ende der Bearbeitung bestimmt). Die Reihenfolge hier ist deshalb
schlicht alphabetisch nach Dateiname.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

from twintag.models.image_pair import ImagePair

JPG_EXTENSIONS = {".jpg", ".jpeg"}
RAW_EXTENSIONS = {".cr2", ".cr3", ".arw"}
SUPPORTED_EXTENSIONS = JPG_EXTENSIONS | RAW_EXTENSIONS

# Erkennt Dateinamen im Zielformat: YYYYMMDD_ID, optional gefolgt von
# weiteren, durch "_" getrennten Tag-Werten. Die ID darf beliebig viele
# Ziffern haben (dynamische Breite, siehe renamer.py).
_EXISTING_FORMAT_RE = re.compile(r"^(\d{8})_(\d+)(?:_.*)?$")


def detect_existing_format(stem: str):
    """
    Prüft, ob `stem` bereits dem Zielformat YYYYMMDD_ID(...) entspricht.

    Gibt bei Erfolg (date, id) zurück, sonst None. Ungültige Datumswerte
    (z.B. "20261399") werden als "kein Treffer" behandelt.
    """
    match = _EXISTING_FORMAT_RE.match(stem)
    if not match:
        return None
    date_str, id_str = match.group(1), match.group(2)
    try:
        parsed_date = datetime.strptime(date_str, "%Y%m%d").date()
    except ValueError:
        return None
    return parsed_date, int(id_str)


@dataclass
class ScanResult:
    """Ergebnis eines Ordner-Scans, wie in der Übersicht angezeigt."""

    pairs: List[ImagePair] = field(default_factory=list)
    jpg_count: int = 0
    raw_count: int = 0
    unsupported_count: int = 0
    unsupported_files: List[Path] = field(default_factory=list)

    @property
    def pair_count(self) -> int:
        return len(self.pairs)

    @property
    def raw_only_count(self) -> int:
        """
        Anzahl der Paare ohne JPG (nur RAW). Die Vorschau kommt dann aus
        dem in der RAW-Datei eingebetteten Kamera-JPEG (siehe
        gui.image_viewer.ImageViewer._load_full_pixmap) - nicht "keine
        Vorschau", nur eine andere Quelle dafür.
        """
        return sum(1 for p in self.pairs if p.jpg_path is None)

    @property
    def already_formatted_pairs(self) -> List[ImagePair]:
        """Teilmenge von `pairs`, deren Dateiname bereits dem Zielformat entspricht."""
        return [p for p in self.pairs if p.already_formatted]


def _iter_files(folder: Path, recursive: bool):
    if recursive:
        yield from (p for p in folder.rglob("*") if p.is_file())
    else:
        yield from (p for p in folder.iterdir() if p.is_file())


def scan_folder(folder: Path, recursive: bool = False) -> ScanResult:
    """
    Durchsucht `folder` (optional inkl. Unterordnern) nach unterstützten
    Bilddateien und bildet daraus ImagePair-Objekte.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise NotADirectoryError(f"Ordner nicht gefunden: {folder}")

    # Gruppierung nach (Verzeichnis, Dateiname ohne Endung)
    groups: Dict[Tuple[Path, str], Dict[str, Path]] = {}
    unsupported: List[Path] = []
    jpg_count = 0
    raw_count = 0

    for path in _iter_files(folder, recursive):
        suffix = path.suffix.lower()
        key = (path.parent, path.stem)

        if suffix in JPG_EXTENSIONS:
            groups.setdefault(key, {})["jpg"] = path
            jpg_count += 1
        elif suffix in RAW_EXTENSIONS:
            groups.setdefault(key, {})["raw"] = path
            raw_count += 1
        else:
            unsupported.append(path)

    pairs: List[ImagePair] = []
    for (parent, stem), files in groups.items():
        jpg_path = files.get("jpg")
        raw_path = files.get("raw")

        # Aufnahmezeit wird NICHT hier gelesen, siehe Modul-Docstring -
        # pair.capture_datetime bleibt vorerst None und wird erst bei
        # Bedarf nachgeladen.
        pair = ImagePair(
            stem=stem,
            jpg_path=jpg_path,
            raw_path=raw_path,
        )

        existing = detect_existing_format(stem)
        if existing is not None:
            pair.already_formatted = True
            pair.existing_date, pair.existing_id = existing

        pairs.append(pair)

    # Ohne bekannte Aufnahmezeit bleibt nur der Dateiname als sinnvolles
    # Sortierkriterium für die Standard-Bearbeitungsreihenfolge.
    pairs.sort(key=lambda p: p.stem)

    return ScanResult(
        pairs=pairs,
        jpg_count=jpg_count,
        raw_count=raw_count,
        unsupported_count=len(unsupported),
        unsupported_files=unsupported,
    )
