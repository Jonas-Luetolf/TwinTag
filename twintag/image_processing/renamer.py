"""
Führt den finalen Verarbeitungsschritt aus:

1. Als gelöscht markierte Dateien entfernen
2. IDs pro Aufnahmetag vergeben (Breite passt sich dynamisch der Anzahl
   der Bilder an diesem Tag an)
3. Neue Dateinamen bilden:
   YYYYMMDD_ID[_PFLICHTTAG1][_PFLICHTTAG2...][_OPTIONALERTAG...]
   in der Reihenfolge, in der die Tags definiert wurden. Leere Werte
   werden komplett weggelassen (kein Platzhalter). Pflicht-Tags werden
   automatisch aufgenommen, optionale Tags nur, wenn der Benutzer das
   für den jeweiligen Tag-Typ freigegeben hat.
4. Dateien auf der Festplatte umbenennen (JPG und/oder RAW gemeinsam,
   je nachdem, was für dieses Paar tatsächlich vorhanden ist)

Die Reihenfolge ist bewusst so gewählt, dass die ID erst NACH dem
Löschen vergeben wird (siehe Spezifikation).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

from twintag.database.models import TagDefinition
from twintag.models.image_pair import ImagePair

# Zeichen, die in Dateinamen auf allen unterstützten Plattformen
# problematisch sind (Windows ist hier am restriktivsten).
_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')


def sanitize_filename_part(value: str) -> str:
    """Entfernt/ersetzt Zeichen, die in Dateinamen nicht erlaubt sind."""
    value = value.strip()
    value = _INVALID_FILENAME_CHARS.sub("_", value)
    value = value.replace(" ", "_")
    return value


def delete_marked_pairs(pairs: List[ImagePair]) -> List[Path]:
    """
    Löscht die Dateien aller als `marked_delete` markierten Paare
    (JPG und RAW gemeinsam) und gibt die tatsächlich gelöschten Pfade
    zurück (für Logging/Fehlerbehandlung).
    """
    deleted: List[Path] = []
    for pair in pairs:
        if not pair.marked_delete:
            continue
        for path in (pair.jpg_path, pair.raw_path):
            if path is None:
                continue
            try:
                path.unlink(missing_ok=True)
                deleted.append(path)
            except OSError as exc:
                raise OSError(f"Konnte Datei nicht löschen: {path} ({exc})") from exc
    return deleted


def validate_required_tags(
    pairs: List[ImagePair], tag_definitions: List[TagDefinition]
) -> List[tuple]:
    """
    Prüft, ob für jedes Paar alle Pflicht-Tags ausgefüllt sind.

    Gibt eine Liste von (pair, [fehlende_tag_namen]) zurück - nur für
    Paare, bei denen tatsächlich etwas fehlt. Eine leere Liste bedeutet:
    alles vollständig ausgefüllt.
    """
    required_names = [t.name for t in tag_definitions if t.required]
    if not required_names:
        return []

    missing: List[tuple] = []
    for pair in pairs:
        gaps = pair.missing_required_tags(required_names)
        if gaps:
            missing.append((pair, gaps))
    return missing


def assign_ids_and_new_names(
    pairs: List[ImagePair],
    tag_definitions: List[TagDefinition],
    date_offsets: Dict = None,
) -> None:
    """
    Vergibt IDs getrennt pro Aufnahmetag und setzt pair.assigned_id sowie
    pair.new_stem auf jedem Paar.

    `date_offsets` (optional): {datum: höchste_bereits_vergebene_id}.
    Wird ein Datum hier gefunden (z.B. weil im selben Ordner Dateien
    liegen, die bereits im Zielformat benannt sind und NICHT erneut
    getaggt werden sollen), beginnt die ID-Vergabe für dieses Datum erst
    NACH dieser Zahl, statt bei 1 - so entstehen keine ID-Kollisionen mit
    bereits vorhandenen Dateien desselben Aufnahmetags.

    Die Anzahl führender Nullen wird dynamisch so gewählt, dass alle IDs
    innerhalb desselben Aufnahmetags gleich lang sind, unter
    Berücksichtigung des höchsten tatsächlich vergebenen ID-Werts
    (also inkl. eines eventuellen Offsets).

    Tag-Werte werden nur dann in den Dateinamen aufgenommen, wenn sie
    tatsächlich einen Wert haben (kein Platzhalter für leere Felder).
    Pflicht-Tags (tag_definitions[i].required) werden automatisch
    aufgenommen. Optionale Tags werden nur aufgenommen, wenn
    pair.tag_include_in_filename[name] True ist (wird einmalig am Ende
    der Bearbeitung abgefragt). Die Reihenfolge im Dateinamen entspricht
    der Definitionsreihenfolge der Tags.

    Erwartet eine Liste bereits bereinigter (nicht gelöschter, nicht
    übersprungener) Paare. Sortierung innerhalb eines Tages: EXIF-
    Aufnahmezeit, sonst Dateierstellungsdatum (bereits in
    capture_datetime enthalten).
    """
    date_offsets = date_offsets or {}
    by_date: dict = defaultdict(list)
    for pair in pairs:
        # Sicherheitsnetz: normalerweise ist die Aufnahmezeit an dieser
        # Stelle schon bekannt, weil jedes Bild beim Taggen angezeigt und
        # dabei nachgeladen wurde (siehe ImagePair.ensure_capture_datetime).
        # Für Paare, die das aus irgendeinem Grund übersprungen haben,
        # wird hier - spätestens - nachgeladen, da ID und Dateiname ohnehin
        # erst an dieser Stelle endgültig bestimmt werden.
        pair.ensure_capture_datetime()
        by_date[pair.capture_date].append(pair)

    for date, day_pairs in by_date.items():
        day_pairs.sort(key=lambda p: (p.capture_datetime, p.stem))
        start = date_offsets.get(date, 0)
        # Breite so wählen, dass die höchste tatsächlich vergebene ID an
        # diesem Tag (inkl. Offset durch bereits vorhandene Dateien) noch passt.
        highest_id = start + len(day_pairs)
        width = max(1, len(str(highest_id)))
        date_str = date.strftime("%Y%m%d")

        for offset, pair in enumerate(day_pairs, start=1):
            index = start + offset
            pair.assigned_id = index

            parts = [date_str, str(index).zfill(width)]

            for tag_def in tag_definitions:
                value = pair.tag_values.get(tag_def.name, "").strip()
                if not value:
                    continue
                if not tag_def.required and not pair.tag_include_in_filename.get(
                    tag_def.name, False
                ):
                    continue
                parts.append(sanitize_filename_part(value))

            pair.new_stem = "_".join(parts)


def rename_pairs_on_disk(pairs: List[ImagePair]) -> None:
    """
    Benennt JPG- und RAW-Dateien gemäß pair.new_stem um.

    Voraussetzung: assign_ids_and_new_names() wurde bereits aufgerufen.
    """
    for pair in pairs:
        if pair.new_stem is None:
            raise ValueError(f"Keine neue ID für Paar {pair.stem} vergeben.")

        if pair.jpg_path is not None:
            new_jpg_path = pair.jpg_path.with_name(pair.new_stem + pair.jpg_path.suffix)
            pair.jpg_path.rename(new_jpg_path)
            pair.jpg_path = new_jpg_path

        if pair.raw_path is not None:
            new_raw_path = pair.raw_path.with_name(
                pair.new_stem + pair.raw_path.suffix
            )
            pair.raw_path.rename(new_raw_path)
            pair.raw_path = new_raw_path


def finalize_pairs(pairs: List[ImagePair]):
    """
    Führt den ersten Teil des finalen Ablaufs aus:
    1. gelöschte Dateien entfernen
    2. verbleibende Paare zurückgeben

    Gibt (kept_pairs, deleted_paths) zurück. IDs werden hier NICHT
    vergeben - das erfolgt separat über assign_ids_and_new_names(),
    damit der Aufrufer zwischen den Schritten die Übersicht anzeigen kann.
    """
    deleted_paths = delete_marked_pairs(pairs)
    kept_pairs = [p for p in pairs if not p.marked_delete]
    return kept_pairs, deleted_paths
