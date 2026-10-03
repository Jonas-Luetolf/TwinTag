"""
Kapselt den gesamten Zugriff auf die globale SQLite-Datenbank.

Das Schema ist bewusst generisch: Es gibt keine fest einprogrammierten
Spalten für bestimmte Bild-Attribute (wie z.B. "Loktyp"). Stattdessen
werden alle Attribute als frei definierbare Tags verwaltet (Tabellen
`tags` und `photo_tags`). Welche Tags es gibt und ob sie Pflicht oder
optional sind, wird über das Startfenster ("Neue Datenbank erstellen...") oder programmatisch über define_tag() festgelegt.

Die Datenbank speichert ausschließlich Bilder, die NICHT gelöscht wurden.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from twintag.database.models import Photo, TagDefinition


class Database:
    """Dünner Wrapper um sqlite3 mit dem Anwendungsschema."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        # Elternordner der DB-Datei bei Bedarf anlegen
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._migrate_schema()

    # ------------------------------------------------------------------ #
    # Schema
    # ------------------------------------------------------------------ #

    def _create_tables(self) -> None:
        cur = self._conn.cursor()

        # Definierte Tag-Typen, z.B. "Loktyp", "Wetter", "Motiv", "Ort".
        # `required` legt fest, ob der Tag für jedes Bild ausgefüllt
        # werden muss (und automatisch in den Dateinamen kommt) oder
        # optional ist (Aufnahme in den Dateinamen wird abgefragt).
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tags (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                required    INTEGER NOT NULL DEFAULT 0,
                usage_count INTEGER NOT NULL DEFAULT 0,
                last_used   TEXT
            )
            """
        )

        # original_jpg_*/current_jpg_path sind NULL-fähig, da ein Foto
        # auch nur aus einem RAW ohne zugehöriges JPG bestehen kann
        # (siehe models.image_pair.ImagePair) - original_raw_name/-path
        # sind es aus demselben Grund umgekehrt bereits seit jeher.
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS photos (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,

                original_jpg_name   TEXT,
                original_raw_name   TEXT,

                original_jpg_path   TEXT,
                original_raw_path   TEXT,

                new_filename        TEXT NOT NULL,

                current_jpg_path    TEXT,
                current_raw_path    TEXT,

                capture_datetime    TEXT,

                created             TEXT NOT NULL
            )
            """
        )

        # Konkrete Tag-Werte pro Foto, inkl. der Entscheidung, ob der Wert
        # auch in den Dateinamen übernommen werden soll.
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS photo_tags (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id             INTEGER NOT NULL,
                tag_id               INTEGER NOT NULL,
                value                TEXT NOT NULL,
                include_in_filename  INTEGER NOT NULL DEFAULT 0,

                FOREIGN KEY (photo_id) REFERENCES photos (id),
                FOREIGN KEY (tag_id) REFERENCES tags (id)
            )
            """
        )
        self._conn.commit()

    def _migrate_schema(self) -> None:
        """
        Leichte Migration für Datenbanken, die mit einer älteren Version
        dieses Tools angelegt wurden (z.B. fehlende `required`-Spalte in
        `tags`, oder fehlende `current_*_path`-Spalten in `photos`, aus
        einer Version ohne diese Felder).
        """
        cur = self._conn.cursor()

        cur.execute("PRAGMA table_info(tags)")
        tag_columns = {row["name"] for row in cur.fetchall()}
        if "required" not in tag_columns:
            cur.execute(
                "ALTER TABLE tags ADD COLUMN required INTEGER NOT NULL DEFAULT 0"
            )

        cur.execute("PRAGMA table_info(photos)")
        photo_columns = {row["name"] for row in cur.fetchall()}
        if "current_jpg_path" not in photo_columns:
            # Für bereits bestehende Einträge ist der aktuelle Pfad
            # unbekannt (die Datei könnte seither erneut umbenannt worden
            # sein) - als bestmöglicher Fallback wird der ursprüngliche
            # Pfad übernommen, bis der Eintrag erneut verarbeitet wird.
            cur.execute("ALTER TABLE photos ADD COLUMN current_jpg_path TEXT")
            cur.execute(
                "UPDATE photos SET current_jpg_path = original_jpg_path "
                "WHERE current_jpg_path IS NULL"
            )
        if "current_raw_path" not in photo_columns:
            cur.execute("ALTER TABLE photos ADD COLUMN current_raw_path TEXT")
            cur.execute(
                "UPDATE photos SET current_raw_path = original_raw_path "
                "WHERE current_raw_path IS NULL"
            )

        # Seit Unterstützung einzelner RAWs (ohne JPG) dürfen
        # original_jpg_name/-path und current_jpg_path NULL sein. In
        # Datenbanken, die mit einer älteren Version dieses Tools
        # angelegt wurden, tragen diese Spalten noch die ursprüngliche
        # NOT-NULL-Beschränkung aus _create_tables(). SQLite kann eine
        # Spaltenbeschränkung nicht per ALTER TABLE lockern, daher wird
        # die Tabelle in diesem Fall neu aufgebaut.
        cur.execute("PRAGMA table_info(photos)")
        jpg_not_null_columns = {
            "original_jpg_name",
            "original_jpg_path",
            "current_jpg_path",
        }
        needs_rebuild = any(
            row["name"] in jpg_not_null_columns and row["notnull"]
            for row in cur.fetchall()
        )
        if needs_rebuild:
            self._relax_photos_jpg_not_null()

        self._conn.commit()

    def _relax_photos_jpg_not_null(self) -> None:
        """
        Baut die Tabelle `photos` neu auf, damit original_jpg_name,
        original_jpg_path und current_jpg_path NULL sein dürfen (Fotos,
        die nur aus einem RAW ohne JPG bestehen). Bestehende Zeilen
        (inkl. ihrer IDs, wichtig wegen photo_tags.photo_id) werden 1:1
        übernommen. Standard-SQLite-Migrationsmuster, da ALTER TABLE
        keine Spaltenbeschränkungen ändern kann.

        Wichtig: Die neue Tabelle wird unter einem TEMPORÄREN Namen
        angelegt und erst am Ende auf "photos" umbenannt - NICHT
        umgekehrt (alte Tabelle wegbenennen, neue "photos" nennen).
        SQLite aktualisiert bei `ALTER TABLE x RENAME TO y` nämlich
        NICHT zuverlässig die FOREIGN KEY-Definition in `photo_tags`
        (die bliebe dann an den alten Namen gebunden und würde nach dem
        anschließenden DROP auf eine nicht mehr existierende Tabelle
        zeigen). So bleibt `photo_tags.photo_id REFERENCES photos (id)`
        die ganze Zeit über gültig - nur der Inhalt von "photos" wird
        ausgetauscht.
        """
        self._conn.commit()  # keine offene Transaktion für die folgende PRAGMA
        self._conn.execute("PRAGMA foreign_keys = OFF")
        try:
            cur = self._conn.cursor()
            cur.execute(
                """
                CREATE TABLE photos_raw_only_migration (
                    id                  INTEGER PRIMARY KEY AUTOINCREMENT,

                    original_jpg_name   TEXT,
                    original_raw_name   TEXT,

                    original_jpg_path   TEXT,
                    original_raw_path   TEXT,

                    new_filename        TEXT NOT NULL,

                    current_jpg_path    TEXT,
                    current_raw_path    TEXT,

                    capture_datetime    TEXT,

                    created             TEXT NOT NULL
                )
                """
            )
            cur.execute(
                """
                INSERT INTO photos_raw_only_migration (
                    id, original_jpg_name, original_raw_name,
                    original_jpg_path, original_raw_path,
                    new_filename, current_jpg_path, current_raw_path,
                    capture_datetime, created
                )
                SELECT
                    id, original_jpg_name, original_raw_name,
                    original_jpg_path, original_raw_path,
                    new_filename, current_jpg_path, current_raw_path,
                    capture_datetime, created
                FROM photos
                """
            )
            cur.execute("DROP TABLE photos")
            cur.execute(
                "ALTER TABLE photos_raw_only_migration RENAME TO photos"
            )
            self._conn.commit()

            # Sicherstellen, dass die FK-Definition in photo_tags weiterhin
            # auf eine existierende Tabelle zeigt (siehe Docstring oben) -
            # bricht die Migration hier laut, statt eine stillschweigend
            # kaputte Fremdschlüsselbeziehung zu hinterlassen.
            cur.execute("PRAGMA foreign_key_check(photo_tags)")
            dangling = cur.fetchall()
            if dangling:
                raise sqlite3.IntegrityError(
                    f"Migration von 'photos' hat photo_tags-Fremdschlüssel "
                    f"beschädigt: {dangling!r}"
                )
        finally:
            self._conn.execute("PRAGMA foreign_keys = ON")

    # ------------------------------------------------------------------ #
    # Tags (Definitionen + Werte pro Foto)
    # ------------------------------------------------------------------ #

    def get_tag_definitions(self) -> List[TagDefinition]:
        """Liefert alle definierten Tags in Definitionsreihenfolge (id)."""
        cur = self._conn.cursor()
        cur.execute("SELECT * FROM tags ORDER BY id ASC")
        return [
            TagDefinition(
                id=row["id"],
                name=row["name"],
                required=bool(row["required"]),
                usage_count=row["usage_count"],
                last_used=row["last_used"],
            )
            for row in cur.fetchall()
        ]

    def define_tag(self, name: str, required: bool) -> int:
        """
        Legt einen Tag-Typ an oder aktualisiert dessen `required`-Flag,
        falls er schon existiert. Wird vom "Neue Datenbank erstellen..."-Dialog verwendet,
        wo der Benutzer die Pflicht/Optional-Eigenschaft explizit angibt.
        Gibt die Tag-ID zurück.
        """
        name = name.strip()
        cur = self._conn.cursor()
        cur.execute("SELECT id FROM tags WHERE name = ?", (name,))
        row = cur.fetchone()
        if row is not None:
            tag_id = row["id"]
            cur.execute(
                "UPDATE tags SET required = ? WHERE id = ?",
                (1 if required else 0, tag_id),
            )
        else:
            cur.execute(
                "INSERT INTO tags (name, required, usage_count, last_used) "
                "VALUES (?, ?, 0, NULL)",
                (name, 1 if required else 0),
            )
            tag_id = cur.lastrowid
        self._conn.commit()
        return tag_id

    def get_or_create_tag(self, name: str) -> int:
        """
        Gibt die ID eines Tags zurück und aktualisiert usage_count /
        last_used. Legt den Tag an (als optional), falls er unerwartet
        noch nicht existiert. Wird zur Laufzeit beim Speichern eines
        Fotos verwendet - die eigentliche Definition (inkl. `required`)
        erfolgt über `define_tag()`, siehe gui.create_db_dialog.CreateDatabaseDialog.
        """
        name = name.strip()
        now = datetime.now(timezone.utc).isoformat()
        cur = self._conn.cursor()
        cur.execute("SELECT id FROM tags WHERE name = ?", (name,))
        row = cur.fetchone()
        if row is not None:
            tag_id = row["id"]
            cur.execute(
                "UPDATE tags SET usage_count = usage_count + 1, last_used = ? WHERE id = ?",
                (now, tag_id),
            )
        else:
            cur.execute(
                "INSERT INTO tags (name, required, usage_count, last_used) "
                "VALUES (?, 0, 1, ?)",
                (name, now),
            )
            tag_id = cur.lastrowid
        self._conn.commit()
        return tag_id

    def get_tag_value_suggestions(self, tag_id: int, limit: int = 50) -> List[str]:
        """Liefert bereits verwendete Werte für einen Tag (neueste zuerst)."""
        cur = self._conn.cursor()
        cur.execute(
            """
            SELECT DISTINCT value FROM photo_tags
            WHERE tag_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (tag_id, limit),
        )
        return [row["value"] for row in cur.fetchall()]

    def insert_photo_tag(
        self, photo_id: int, tag_id: int, value: str, include_in_filename: bool
    ) -> int:
        """Speichert den Wert eines Tags für ein konkretes Foto (Tabelle photo_tags)."""
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO photo_tags (photo_id, tag_id, value, include_in_filename)
            VALUES (?, ?, ?, ?)
            """,
            (photo_id, tag_id, value, 1 if include_in_filename else 0),
        )
        self._conn.commit()
        return cur.lastrowid

    # ------------------------------------------------------------------ #
    # Fotos
    # ------------------------------------------------------------------ #

    def insert_photo(self, photo: Photo) -> int:
        """Speichert ein fertig verarbeitetes (nicht gelöschtes) Foto und gibt seine ID zurück."""
        cur = self._conn.cursor()
        cur.execute(
            """
            INSERT INTO photos (
                original_jpg_name, original_raw_name,
                original_jpg_path, original_raw_path,
                new_filename,
                current_jpg_path, current_raw_path,
                capture_datetime,
                created
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                photo.original_jpg_name,
                photo.original_raw_name,
                photo.original_jpg_path,
                photo.original_raw_path,
                photo.new_filename,
                photo.current_jpg_path,
                photo.current_raw_path,
                photo.capture_datetime,
                photo.created,
            ),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_all_photos(self) -> List[Photo]:
        cur = self._conn.cursor()
        cur.execute(
            """
            SELECT id, original_jpg_name, original_raw_name,
                   original_jpg_path, original_raw_path,
                   new_filename, current_jpg_path, current_raw_path,
                   capture_datetime, created
            FROM photos ORDER BY new_filename
            """
        )
        return [Photo(**dict(row)) for row in cur.fetchall()]

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
