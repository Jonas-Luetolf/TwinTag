# TwinTag
Tag your images with a smile.

Eine plattformunabhängige (Windows / Linux / macOS) GUI-Anwendung zum
Sortieren, Taggen und Umbenennen von Fotos. Verwaltet JPG+RAW-Paare,
aber auch einzelne JPGs oder RAWs ohne Gegenstück.

## KI-Hinweis

Ein grosser Teil dieses Projekts wurde mit Unterstützung von KI entwickelt. Trotz sorgfältiger Prüfung können Fehler oder Sicherheitsprobleme enthalten sein. Bitte überprüfe den Code vor dem produktiven Einsatz eigenständig.

TwinTag ist ursprünglich für Eisenbahn-Trainspotting-Fotos entstanden,
ist aber **komplett generisch**: Es gibt keine fest einprogrammierten
Felder wie "Loktyp" mehr. Stattdessen definierst du selbst beliebige
**Tags** (Pflicht oder optional) - damit eignet sich TwinTag für jede
Art von Fotosammlung (Vogelbeobachtung, Autos, Flugzeuge, ...).

## Funktionsumfang

- Drei Tabs: **Start** (Datenbank wählen/anlegen inkl. Tag-Definition,
  Ordner importieren - mehrere Ordner nacheinander, ohne Neustart),
  **Taggen** (Explorer-artige Kachelansicht aller importierten
  Bilder, von der aus einzelne Bilder geöffnet werden) und **Datenbank**
  (erfasste Bilder ansehen).
- Tab "Datenbank": zeigt die Ordner neben der
  Datenbankdatei, durchsucht Dateinamen und Tag-Werte, filtert über
  eine Seitenleiste nach Tags und Status (es werden nur Werte
  angeboten, die zu den übrigen Filtern passen) und prüft, ob die erfassten Dateien noch vorhanden oder
  verschoben sind. Doppelklick öffnet ein Bild mit der
  Standardanwendung des Systems. Sortierbar nach Name,
  Aufnahmezeit oder Tag. "Nicht erfasst" zeigt Bilder ohne
  Datenbankeintrag; nur diese lassen sich direkt von dort zum Taggen
  importieren. "Pfade reparieren" trägt bei verschobenen Bildern den
  gefundenen Ort ein (nach einer Sicherungskopie der Datenbank).
  Gibt es eine Datei mehrfach, wird nichts geraten.
  Bearbeitungsdateien (`.xmp`, `.rrdata`) werden beim Foto angezeigt.
  "dieguten importieren" ordnet die Bilder aus `dieguten`-Ordnern
  (unterhalb des Datenbankordners) anhand des Namens dem Original zu
  (`Name`, `Name_edited`, `Name_edited_...`); Exporte ohne Original
  werden nicht übernommen. Der Filter "Export" zeigt danach, was
  exportiert ist. Exportierte Fotos werden mit ihrem neusten Export als
  Vorschau gezeigt, und Doppelklick öffnet diesen.
- Bildpfade werden relativ zum Ordner der Datenbank gespeichert, eine
  Sammlung lässt sich also als Ganzes verschieben. Nur Bilder ausserhalb
  dieses Ordners behalten absolute Pfade (mit Rückfrage beim Import).
- In der Kachelansicht zeigt ein kleines Icon bereits getaggte Bilder,
  ein rotes Icon zum Löschen vorgemerkte. Mehrere Kacheln auswählen
  (Strg/Umschalt+Klick) und "Batch benennen" übernimmt die am ersten
  ausgewählten Bild eingegebenen Tags auf alle anderen - praktisch für
  mehrere Aufnahmen desselben Motivs. Doppelklick auf eine Kachel
  öffnet genau dieses Bild im Bild-für-Bild-Ablauf ("◀ Übersicht"
  oder Esc führt zurück).
- Erkennt JPG+RAW-Paare automatisch über den Dateinamen. Einzelne
  JPGs oder RAWs funktionieren ebenso; für ein RAW ohne JPG kommt die
  Vorschau aus dem darin eingebetteten Kamera-Vorschaubild.
- Beliebig viele frei definierte Tags pro Bild (Pflicht/optional) mit
  Autovervollständigung aus der Datenbank und der aktuellen Sitzung.
- Erkennt bereits umbenannte Dateien aus früheren Läufen und lässt
  dich pro Datei entscheiden, ob sie erneut bearbeitet oder
  übersprungen wird - IDs bleiben dabei über alle Ordner/Läufe
  hinweg eindeutig.
- "Nur JPG": behält vom Paar nur das JPG, die RAW-Datei wird beim
  Abschliessen gelöscht (vorher in der Zusammenfassung sichtbar).
- Markieren zum Löschen (nochmal drücken hebt es auf), vollständige
  Tastatursteuerung mit gleichwertigen Buttons.
- "Exportieren...": speichert das aktuelle Bild (bei einem Paar JPG
  UND RAW zusammen) an einem frei wählbaren Ort und entfernt es aus
  der Sitzung - für Bilder, die man behalten, aber nicht umbenennen/
  löschen oder in die Datenbank aufnehmen will.
- "Früh abschliessen": verarbeitet nur bereits bearbeitete Bilder,
  der Rest bleibt unangetastet im Ordner liegen.
- Automatische Umbenennung nach dem Schema
  `YYYYMMDD_ID[_Tag1][_Tag2...]`, mit vollständiger Vorschau aller
  Löschungen/Umbenennungen vor jeder Änderung.
- Globale SQLite-Datenbank für alle verarbeiteten Fotos und Tags.

## Voraussetzungen

- **[exiftool](https://exiftool.org/)** im `PATH`, damit Aufnahmezeiten
  aus EXIF gelesen werden können. Fehlt es, greift TwinTag automatisch
  auf das Dateisystem-Datum zurück (Warnung beim Start, kein Fehler).
  - Linux: `sudo apt install libimage-exiftool-perl` bzw.
    `sudo pacman -S perl-image-exiftool`
  - macOS: `brew install exiftool`
  - Windows: Installer von <https://exiftool.org/> - Datei in
    `exiftool.exe` umbenennen und in einen PATH-Ordner legen.
- **Python 3.12+** nur bei Installation aus dem Quellcode - die
  fertigen Pakete unten brauchen das nicht.

## Installation

Am einfachsten über ein vorgebautes Paket (kein Python nötig):

- **Linux:** `TwinTag-<version>-x86_64.AppImage` laden, ausführbar
  machen (`chmod +x`) und starten.
- **Windows:** `TwinTag-<version>-Setup.exe` ausführen - `exiftool.exe`
  ist bereits enthalten.
- **macOS:** `TwinTag-<version>-<arch>.dmg` öffnen, App nach
  `/Applications` ziehen. Nicht signiert - beim ersten Start per
  Rechtsklick -> *Öffnen* freigeben.

Aus dem Quellcode (im Projektverzeichnis):

```bash
python -m venv .venv && source .venv/bin/activate
pip install .
```

Wie die fertigen Pakete gebaut werden (auch ohne eigenen Windows-/
Mac-Rechner, per GitHub Actions): [`packaging/README.md`](packaging/README.md).

## Nutzung

```bash
twintag
```

öffnet das Hauptfenster im Tab "Start": Datenbank auswählen oder neu
anlegen (inkl. Tag-Definition), danach einen Ordner importieren. Das
wechselt automatisch zum Tab "Taggen" mit einer Kachelansicht aller
gefundenen Bilder. Von dort aus entweder "Bearbeitung starten", um sie
wie gewohnt Bild für Bild zu taggen oder zum Löschen zu markieren,
oder einzelne Kacheln per Doppelklick gezielt öffnen, oder mehrere
Kacheln auswählen und per "Batch benennen" gemeinsam taggen. Vor jeder
tatsächlichen Änderung zeigt eine Zusammenfassung alle geplanten
Löschungen/Umbenennungen zur Bestätigung.

Tastenkürzel: `Enter`/`→` speichert & geht weiter, `←` zurück, `Entf`
markiert zum Löschen (nochmal hebt es auf) -
jede Aktion hat zusätzlich einen gleichwertigen Button.

## Projektstruktur

```
twintag/
├── main.py                   # Einstiegspunkt
├── gui/                       # Hauptfenster mit 3 Tabs, Dialoge, Theme
├── database/                  # SQLite-Zugriff + Datenmodelle
├── image_processing/          # Ordner-Scan, EXIF, Umbenennen/Löschen
└── models/                    # Laufzeit-Datenmodell (im Speicher)
```

## Bekannte Einschränkungen

- Keine Statistikansicht. Tags
  umbenennen und Bilder neu taggen ist noch nicht möglich.
- Für ein RAW ohne JPG gibt es nur eine Vorschau, wenn die Datei ein
  eingebettetes Kamera-Vorschaubild enthält.
- Tags können aktuell nur beim Erstellen der Datenbank definiert
  werden, nicht nachträglich in der Bearbeitungsansicht.
