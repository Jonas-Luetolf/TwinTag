"""Kommandozeilen-Argumente für TwinTag."""

from __future__ import annotations

import argparse
from pathlib import Path


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="twintag",
        description=(
            "TwinTag - GUI zum Sortieren, Bewerten, Taggen und "
            "Umbenennen von Fotos (JPG+RAW-Paare)."
        ),
    )
    parser.add_argument(
        "--db",
        required=True,
        type=Path,
        help="Pfad zur (globalen) SQLite-Datenbankdatei.",
    )
    parser.add_argument(
        "--folder",
        required=True,
        type=Path,
        help="Pfad zum zu importierenden Foto-Ordner.",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="Unterordner ebenfalls durchsuchen.",
    )
    return parser.parse_args(argv)
