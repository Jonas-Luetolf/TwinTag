"""
Wraps all access to the global SQLite database.

The schema is deliberately generic: no hardcoded columns for specific
image attributes (like "Loktyp"). Instead, every attribute is a freely
defined tag (tables `tags` and `photo_tags`). Which tags exist and
whether they're required is set via the launcher window ("Neue
Datenbank erstellen...") or programmatically via define_tag().

The database only stores images that were NOT deleted.

current_*_path is stored relative to the database's folder (with "/"
separators), so a collection can be moved as a whole. Files outside
that folder keep their absolute path, as do older entries until they
are repaired (see gui.inspector_tab). original_*_path only documents
where a file came from and is stored as given.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from twintag.database.models import Photo, TagDefinition


class Database:
    """Thin wrapper around sqlite3 with the app's schema."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        # Create the parent folder if needed
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        self._migrate_schema()

    # Paths

    @property
    def root(self) -> Path:
        """Folder containing the database file."""
        return self.db_path.resolve().parent

    def is_below_root(self, path: Path) -> bool:
        return Path(path).resolve().is_relative_to(self.root)

    def stored_path(self, path: Optional[str]) -> Optional[str]:
        """How a current_*_path is written, see module docstring."""
        if not path:
            return None
        # Resolve the folder only, so a linked file keeps its own name.
        absolute = Path(path).parent.resolve() / Path(path).name
        if absolute.is_relative_to(self.root):
            return absolute.relative_to(self.root).as_posix()
        return str(absolute)

    # Schema

    def _create_tables(self) -> None:
        cur = self._conn.cursor()

        # Defined tag types, e.g. "Loktyp", "Wetter", "Motiv", "Ort".
        # `required` decides whether the tag must be filled in for
        # every image (and is always added to the filename) or is
        # optional (filename inclusion is asked about separately).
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

        # original_jpg_*/current_jpg_path are nullable since a photo
        # can consist of just a RAW with no matching JPG (see
        # models.image_pair.ImagePair) - original_raw_name/-path have
        # always been nullable for the same reason.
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

        # Actual tag values per photo, including whether the value was
        # included in the filename.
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
        # Edited versions of a photo, path written like current_*_path.
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS photo_exports (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id  INTEGER NOT NULL,
                path      TEXT NOT NULL UNIQUE,

                FOREIGN KEY (photo_id) REFERENCES photos (id)
            )
            """
        )
        self._conn.commit()

    def _migrate_schema(self) -> None:
        """
        Light migration for databases created with an older version of
        this tool (e.g. missing `required` column in `tags`, or
        missing `current_*_path` columns in `photos`).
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
            # The current path is unknown for existing rows (the file
            # may have been renamed again since) - fall back to the
            # original path until the entry is processed again.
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

        # Since lone-RAW support was added, original_jpg_name/-path and
        # current_jpg_path may be NULL. Databases from an older version
        # still carry the original NOT NULL constraint from
        # _create_tables(). SQLite can't relax a column constraint via
        # ALTER TABLE, so the table is rebuilt in that case.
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
        Rebuilds the `photos` table so original_jpg_name,
        original_jpg_path, and current_jpg_path can be NULL (photos
        that are just a RAW with no JPG). Existing rows (including
        their IDs, which photo_tags.photo_id depends on) are copied
        over as-is. Standard SQLite migration pattern, since ALTER
        TABLE can't change column constraints.

        Important: the new table is created under a TEMPORARY name and
        only renamed to "photos" at the end - NOT the other way around
        (renaming the old table away, then naming the new one
        "photos"). `ALTER TABLE x RENAME TO y` doesn't reliably update
        the FOREIGN KEY definition in `photo_tags` (it would stay bound
        to the old name and point at a dropped table afterwards). This
        way, `photo_tags.photo_id REFERENCES photos (id)` stays valid
        throughout - only the content of "photos" changes.
        """
        self._conn.commit()  # no open transaction for the PRAGMA below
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

            # Make sure the FK in photo_tags still points at an
            # existing table (see docstring above) - fail loudly here
            # instead of silently leaving a broken foreign key.
            cur.execute("PRAGMA foreign_key_check(photo_tags)")
            dangling = cur.fetchall()
            if dangling:
                raise sqlite3.IntegrityError(
                    f"Migration von 'photos' hat photo_tags-Fremdschlüssel "
                    f"beschädigt: {dangling!r}"
                )
        finally:
            self._conn.execute("PRAGMA foreign_keys = ON")

    # Tags (definitions + per-photo values)

    def get_tag_definitions(self) -> List[TagDefinition]:
        """All defined tags, in definition order (id)."""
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
        Creates a tag type, or updates its `required` flag if it
        already exists. Used by the "Neue Datenbank erstellen..."
        dialog, where the user sets required/optional explicitly.
        Returns the tag ID.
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
        Returns a tag's ID and bumps usage_count/last_used. Creates
        the tag (as optional) if it unexpectedly doesn't exist yet -
        the actual definition (incl. `required`) happens via
        `define_tag()`, see gui.create_db_dialog.CreateDatabaseDialog.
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
        """Previously used values for a tag (newest first)."""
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
        """Stores one tag's value for a specific photo (table photo_tags)."""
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

    def get_all_photo_tags(self) -> Dict[int, Dict[str, str]]:
        """Tag values of all photos: photo ID -> {tag name: value}."""
        cur = self._conn.cursor()
        cur.execute(
            """
            SELECT photo_tags.photo_id, tags.name, photo_tags.value
            FROM photo_tags JOIN tags ON tags.id = photo_tags.tag_id
            ORDER BY tags.id
            """
        )
        result: Dict[int, Dict[str, str]] = {}
        for row in cur.fetchall():
            result.setdefault(row["photo_id"], {})[row["name"]] = row["value"]
        return result

    # Photos

    def insert_photo(self, photo: Photo) -> int:
        """Stores a fully processed (not deleted) photo and returns its ID."""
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
                self.stored_path(photo.current_jpg_path),
                self.stored_path(photo.current_raw_path),
                photo.capture_datetime,
                photo.created,
            ),
        )
        self._conn.commit()
        return cur.lastrowid

    def get_all_photos(self) -> List[Photo]:
        """All photos ever processed, sorted by their new filename."""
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

    def update_current_paths(
        self, paths: Dict[int, Tuple[Optional[str], Optional[str]]]
    ) -> None:
        """
        Sets (current_jpg_path, current_raw_path) per photo ID, all or
        nothing. Values are written as given - pass them through
        stored_path() first.
        """
        with self._conn:
            self._conn.executemany(
                "UPDATE photos SET current_jpg_path = ?, current_raw_path = ? "
                "WHERE id = ?",
                [(jpg, raw, photo_id) for photo_id, (jpg, raw) in paths.items()],
            )

    def get_all_exports(self) -> Dict[int, List[str]]:
        """Stored export paths: photo ID -> paths."""
        exports: Dict[int, List[str]] = {}
        for row in self._conn.execute(
            "SELECT photo_id, path FROM photo_exports ORDER BY path"
        ):
            exports.setdefault(row["photo_id"], []).append(row["path"])
        return exports

    def update_exports(
        self, added: List[Tuple[int, str]], removed: List[str]
    ) -> None:
        """
        Adds (photo ID, stored path) records and removes paths, all or
        nothing.
        """
        with self._conn:
            self._conn.executemany(
                "DELETE FROM photo_exports WHERE path = ?", [(p,) for p in removed]
            )
            self._conn.executemany(
                "INSERT OR REPLACE INTO photo_exports (photo_id, path) "
                "VALUES (?, ?)",
                added,
            )

    def backup(self) -> Path:
        """Copies the database next to itself and returns the copy's path."""
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.db_path.with_name(
            f"{self.db_path.stem}.backup-{stamp}{self.db_path.suffix}"
        )
        copy = sqlite3.connect(str(target))
        try:
            self._conn.backup(copy)
        finally:
            copy.close()
        return target

    # Lifecycle

    @property
    def change_count(self) -> int:
        """Grows with every write through this connection."""
        return self._conn.total_changes

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
