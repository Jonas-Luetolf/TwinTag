"""Kommandozeilen-Argumente für TwinTag."""

from __future__ import annotations

import argparse
from pathlib import Path


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="twintag",
        description=(
            "TwinTag - GUI zum Sortieren, Bewerten, Taggen und "
            "Umbenennen von Fotos (JPG+RAW-Paare). Ohne Argumente "
            "aufgerufen, öffnet sich ein Startfenster, über das "
            "Datenbank und Import-Ordner interaktiv ausgewählt werden "
            "können. --db und --folder sind ein Shortcut für erfahrene "
            "Nutzer, um direkt in die Bearbeitung zu springen."
        ),
    )
    parser.add_argument(
        "--db",
        required=False,
        default=None,
        type=Path,
        help=(
            "Pfad zur (globalen) SQLite-Datenbankdatei. Zusammen mit "
            "--folder überspringt dies das Startfenster und öffnet "
            "direkt die Bearbeitung. Ohne diese Option erscheint das "
            "Startfenster zur interaktiven Auswahl."
        ),
    )
    parser.add_argument(
        "--folder",
        required=False,
        default=None,
        type=Path,
        help="Pfad zum zu importierenden Foto-Ordner (siehe --db).",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Unterordner ebenfalls durchsuchen (nur zusammen mit --db/--folder relevant).",
    )
    return parser.parse_args(argv)
