"""
Interaktives Setup-Skript für die TwinTag-Datenbank.

Legt die SQLite-Datenbank (inkl. Schema) an, falls sie noch nicht
existiert, und fragt danach interaktiv ab, welche Tags zur Verfügung
stehen sollen. Für jeden Tag wird explizit festgelegt, ob er PFLICHT
(muss für jedes Bild ausgefüllt werden, wird automatisch in den
Dateinamen übernommen) oder OPTIONAL (kann leer bleiben, Aufnahme in
den Dateinamen wird beim Abschließen der Bearbeitung abgefragt) ist.

Es gibt keine fest einprogrammierten Tags mehr - TwinTag ist damit
nicht auf Trainspotting-Fotos beschränkt, sondern für beliebige
Foto-Kategorien nutzbar. Für den klassischen Trainspotting-Anwendungsfall
würde man hier z.B. "Loktyp" und "Loknummer" als Pflicht-Tags anlegen.

Aufruf:
    twintag-setup --db DATABASE_PATH

Beispiel:
    twintag-setup --db ~/twintag.db
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from twintag.database.database import Database


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="twintag-setup",
        description=(
            "Legt die TwinTag-Datenbank an und fragt interaktiv "
            "die gewünschten Tags (Pflicht oder optional) ab."
        ),
    )
    parser.add_argument(
        "--db",
        required=True,
        type=Path,
        help="Pfad zur (neuen oder bestehenden) SQLite-Datenbankdatei.",
    )
    return parser.parse_args(argv)


def _ask_yes_no(prompt: str, default: bool = False) -> bool:
    suffix = " [J/n]: " if default else " [j/N]: "
    while True:
        try:
            answer = input(prompt + suffix).strip().lower()
        except EOFError:
            return default
        if not answer:
            return default
        if answer in ("j", "ja", "y", "yes"):
            return True
        if answer in ("n", "nein", "no"):
            return False
        print("Bitte mit 'j' oder 'n' antworten.")


def _print_current_tags(db: Database) -> None:
    definitions = db.get_tag_definitions()
    if not definitions:
        print("\nEs sind noch keine Tags definiert.")
        return
    print("\nAktuell definierte Tags:")
    for tag in definitions:
        kind = "PFLICHT" if tag.required else "optional"
        print(f"  - {tag.name}  ({kind})")


def _ask_tags_interactively(db: Database) -> None:
    _print_current_tags(db)

    print(
        "\nDu kannst jetzt beliebig viele Tags definieren, z.B. "
        "'Loktyp', 'Loknummer', 'Wetter', 'Standort', 'Motiv', ... .\n"
        "Für jeden Tag wird gefragt, ob er PFLICHT ist (muss für jedes "
        "Bild ausgefüllt werden, wird automatisch in den Dateinamen "
        "übernommen) oder OPTIONAL (darf leer bleiben, Aufnahme in den "
        "Dateinamen wird später einmalig abgefragt).\n"
        "Die Reihenfolge, in der du die Tags hier definierst, ist auch "
        "die Reihenfolge im späteren Dateinamen.\n"
        "Leere Eingabe beim Namen beendet die Erfassung."
    )

    added = []
    while True:
        try:
            name = input("\nNeuer Tag-Name (Enter zum Beenden): ").strip()
        except EOFError:
            break
        if not name:
            break

        required = _ask_yes_no(f"Ist '{name}' ein Pflicht-Tag?", default=False)
        db.define_tag(name, required=required)
        added.append((name, required))
        kind = "PFLICHT" if required else "optional"
        print(f"  -> Tag '{name}' ({kind}) gespeichert.")

    if added:
        summary = ", ".join(f"{n} ({'PFLICHT' if r else 'optional'})" for n, r in added)
        print(f"\n{len(added)} Tag(s) angelegt/aktualisiert: {summary}")
    else:
        print("\nEs wurden keine neuen Tags hinzugefügt.")


def main(argv=None) -> int:
    args = parse_args(argv)
    db_path = args.db.expanduser()

    try:
        db = Database(db_path)
    except Exception as exc:  # noqa: BLE001
        print(f"Fehler beim Anlegen/Öffnen der Datenbank: {exc}", file=sys.stderr)
        return 1

    print(f"Datenbank bereit unter: {db_path}")

    _ask_tags_interactively(db)

    print()
    _print_current_tags(db)

    db.close()
    print("\nSetup abgeschlossen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
