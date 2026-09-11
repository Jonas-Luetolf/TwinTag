"""
Persistente Datenmodelle, die 1:1 den Tabellen der SQLite-Datenbank
entsprechen (siehe database.database.Database für das Schema).

Das Tool ist bewusst generisch gehalten: Es gibt keine fest einprogrammierten
Felder wie "Loktyp" oder "Loknummer" mehr. Stattdessen werden alle
Bild-Attribute als frei definierbare "Tags" verwaltet (siehe TagDefinition
und PhotoTag). Jeder Tag kann beim Erstellen der Datenbank (siehe gui.create_db_dialog.CreateDatabaseDialog) als
Pflichtfeld oder optional markiert werden. Damit lässt sich das Tool auch
für andere Arten von Fotosammlungen als Trainspotting verwenden.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class TagDefinition:
    """
    Ein definierter Tag-Typ (Tabelle tags).

    `required=True` bedeutet: Dieser Tag muss für jedes Bild ausgefüllt
    werden und wird automatisch (ohne Rückfrage) in den Dateinamen
    aufgenommen. `required=False` bedeutet: der Tag ist optional; ob ein
    eingegebener Wert in den Dateinamen übernommen wird, wird einmalig am
    Ende der Bearbeitung abgefragt.
    """

    id: Optional[int]
    name: str
    required: bool = False
    usage_count: int = 0
    last_used: Optional[str] = None  # ISO-Zeitstempel als String


@dataclass
class PhotoTag:
    """Der Wert eines Tags für ein konkretes Foto (Tabelle photo_tags)."""

    id: Optional[int]
    photo_id: int
    tag_id: int
    value: str
    include_in_filename: bool = False


@dataclass
class Photo:
    """
    Ein behaltenes, fertig verarbeitetes Foto (Tabelle photos).

    JPG- und RAW-Felder sind beide optional (nie aber gleichzeitig
    beide None) - unterstützt werden JPG+RAW-Paare, einzelne JPGs und
    einzelne RAWs (siehe models.image_pair.ImagePair).
    """

    id: Optional[int]

    original_jpg_name: Optional[str]
    original_raw_name: Optional[str]

    original_jpg_path: Optional[str]
    original_raw_path: Optional[str]

    new_filename: str  # Basisname ohne Endung, z.B. 20260708_001_Re460_460012

    # Vollständiger Pfad der Datei NACH dem Umbenennen - also der Pfad,
    # unter dem die Datei tatsächlich aktuell auf der Festplatte liegt.
    current_jpg_path: Optional[str]
    current_raw_path: Optional[str]

    capture_datetime: Optional[str]  # ISO-Zeitstempel als String

    created: str  # ISO-Zeitstempel als String
