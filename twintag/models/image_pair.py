"""
Laufzeit-Datenmodell für ein Bild (JPG, RAW, oder JPG+RAW-Paar).

Dieses Modell wird während der gesamten Bearbeitung im Speicher gehalten.
Erst am Ende (nach Bestätigung durch den Benutzer) werden daraus
Datenbank-Einträge (siehe database.models.Photo/PhotoTag) und tatsächliche
Datei-Umbenennungen erzeugt.

Es gibt keine fest einprogrammierten Bild-Attribute mehr (wie früher
"Loktyp"/"Loknummer") - alle Attribute werden generisch über `tag_values`
gehalten, passend zu den in der Datenbank definierten Tags (siehe
database.models.TagDefinition).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

from twintag.image_processing.exif_reader import get_capture_datetime


@dataclass
class ImagePair:
    """
    Repräsentiert eine über den Dateinamen zusammengehörige Datei-Gruppe:
    JPG+RAW-Paar, einzelnes JPG oder einzelnes RAW. Mindestens einer der
    beiden Pfade ist gesetzt - welcher, entscheidet der Scanner
    (scanner.scan_folder()) anhand der im Ordner tatsächlich vorhandenen
    Dateien.
    """

    stem: str                        # Dateiname ohne Endung, z.B. "IMG_1234"
    jpg_path: Optional[Path] = None  # Pfad zur JPG-Datei, falls vorhanden
    raw_path: Optional[Path] = None  # Pfad zur RAW-Datei, falls vorhanden

    # Aufnahmezeit-Informationen
    capture_datetime: Optional[datetime] = None
    capture_time_source: str = "unknown"  # "exif" oder "filesystem"

    # Wird beim Scan gesetzt, falls der Dateiname bereits dem Zielformat
    # YYYYMMDD_ID(...) entspricht (siehe scanner.detect_existing_format).
    # existing_date/existing_id stammen dann direkt aus dem Dateinamen,
    # nicht aus EXIF - so bleibt die bereits vergebene ID nachvollziehbar,
    # auch wenn dieses Bild NICHT erneut getaggt wird.
    already_formatted: bool = False
    existing_date: Optional[date] = None
    existing_id: Optional[int] = None

    # Tag-Name -> eingegebener Wert. Enthält immer alle aktuell
    # definierten Tags als Keys (auch mit leerem Wert), damit die
    # Reihenfolge stabil der Definitionsreihenfolge in der DB entspricht.
    tag_values: Dict[str, str] = field(default_factory=dict)
    # Tag-Name -> soll der Wert (falls nicht leer) in den Dateinamen
    # übernommen werden? Für Pflicht-Tags immer True (automatisch, keine
    # Rückfrage). Für optionale Tags wird dies einmalig am Ende der
    # Bearbeitung abgefragt.
    tag_include_in_filename: Dict[str, bool] = field(default_factory=dict)

    # Status-Flags
    marked_delete: bool = False
    edited: bool = False

    # Wird erst nach der finalen ID-Vergabe gesetzt
    assigned_id: Optional[int] = None
    new_stem: Optional[str] = None  # neuer Dateiname ohne Endung

    @property
    def has_raw(self) -> bool:
        return self.raw_path is not None

    @property
    def has_jpg(self) -> bool:
        return self.jpg_path is not None

    @property
    def all_paths(self) -> List[Path]:
        """Alle tatsächlich vorhandenen Dateipfade (JPG und/oder RAW)."""
        return [p for p in (self.jpg_path, self.raw_path) if p is not None]

    @property
    def display_path(self) -> Path:
        """
        Pfad, der für Vorschau/Anzeige-Zwecke herangezogen wird: das JPG,
        falls vorhanden, sonst das RAW (bei einem RAW-Alleingang gibt es
        keine Bild-Vorschau, siehe gui.image_viewer.ImageViewer.load_pair).
        """
        return self.jpg_path if self.jpg_path is not None else self.raw_path

    @property
    def capture_date(self):
        """Reines Datum (ohne Uhrzeit) für die Gruppierung pro Aufnahmetag."""
        if self.capture_datetime is None:
            return None
        return self.capture_datetime.date()

    def ensure_capture_datetime(self) -> None:
        """
        Lädt die Aufnahmezeit nach, falls sie noch nicht bekannt ist, und
        cacht sie auf dem Paar (danach ein reiner Attributzugriff, kein
        erneuter exiftool-Aufruf).

        scanner.scan_folder() liest die Aufnahmezeit bewusst NICHT beim
        Scan (ein exiftool-Prozessstart pro Bild war bei ein paar hundert
        Bildern spürbar langsam, bevor der Benutzer überhaupt anfangen
        konnte zu taggen). Stattdessen wird hier lazy nachgeladen: einmal
        beim Anzeigen eines Bildes (gui.image_viewer.ImageViewer.load_pair)
        und als Sicherheitsnetz für alle noch nicht angezeigten Paare in
        renamer.assign_ids_and_new_names() - dort wird die Aufnahmezeit
        für die Gruppierung/Sortierung pro Tag ohnehin zwingend gebraucht,
        und ID sowie Dateiname werden erst an dieser Stelle, am Ende der
        gesamten Bearbeitung, bestimmt.
        """
        if self.capture_datetime is not None:
            return
        self.capture_datetime, self.capture_time_source = get_capture_datetime(
            self.display_path
        )

    def missing_required_tags(self, required_tag_names: list[str]) -> list[str]:
        """Gibt die Namen aller Pflicht-Tags zurück, die (noch) leer sind."""
        return [
            name
            for name in required_tag_names
            if not self.tag_values.get(name, "").strip()
        ]

    def snapshot(self) -> dict:
        """Erzeugt eine Kopie der editierbaren Felder für die Undo-Funktion."""
        return {
            "tag_values": dict(self.tag_values),
            "tag_include_in_filename": dict(self.tag_include_in_filename),
            "marked_delete": self.marked_delete,
            "edited": self.edited,
        }

    def restore(self, snapshot: dict) -> None:
        """Stellt editierbare Felder aus einem Snapshot wieder her (Undo)."""
        self.tag_values = dict(snapshot["tag_values"])
        self.tag_include_in_filename = dict(snapshot["tag_include_in_filename"])
        self.marked_delete = snapshot["marked_delete"]
        self.edited = snapshot["edited"]
