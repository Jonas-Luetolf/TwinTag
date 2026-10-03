# TwinTag
Tag your images with a smile.

Eine plattformunabhängige (Windows / Linux / macOS) GUI-Anwendung zum
Sortieren, Bewerten, Taggen und Umbenennen von Fotos. Verwaltet JPG- und
RAW-Dateien (Canon CR2/CR3, Sony ARW) als Paare - JPG+RAW gemeinsam,
aber auch einzelne JPGs oder einzelne RAWs ohne zugehöriges Gegenstück.

## KI-Hinweis

Ein grosser Teil dieses Projekts wurde mit Unterstützung von KI entwickelt. Trotz sorgfältiger Prüfung können Fehler oder Sicherheitsprobleme enthalten sein. Bitte überprüfe den Code vor dem produktiven Einsatz eigenständig.

TwinTag ist ursprünglich für Eisenbahn-Trainspotting-Fotos entstanden,
ist aber **komplett generisch aufgebaut**: Es gibt keine fest
einprogrammierten Felder wie "Loktyp" oder "Loknummer" mehr. Stattdessen
definierst du selbst beliebige **Tags** (z.B. "Loktyp", "Loknummer",
"Wetter", "Motiv", "Ort", "Fotograf", ...) im Startfenster über "Neue
Datenbank erstellen..." - damit lässt sich TwinTag für beliebige
Foto-Kategorien einsetzen (Vogelbeobachtung, Autos, Flugzeuge, ...).

## Funktionsumfang

- **Startfenster** beim Programmstart: Datenbank per Datei-Dialog
  auswählen (oder neu anlegen) und Ordner per Ordner-Dialog importieren
  - kein Zusammenbasteln von Kommandozeilenaufrufen nötig. Bleibt offen,
  sodass mehrere Ordner nacheinander importiert werden können.
- Import eines Ordners (optional inkl. Unterordner) mit automatischer
  Zuordnung von JPG- und RAW-Dateien über den identischen Dateinamen.
  Einzelne JPGs und einzelne RAWs (ohne Gegenstück) werden ebenfalls
  unterstützt - für ein RAW ohne JPG wird die Vorschau aus dem darin
  eingebetteten Kamera-Vorschaubild gewonnen (per exiftool, nur im
  Speicher, keine temporäre Datei); ohne exiftool bzw. ohne ein solches
  eingebettetes Bild erscheint stattdessen ein Hinweistext.
- Anzeige der JPGs mit Aufnahmezeit (aus EXIF, sonst Dateisystem-Fallback;
  bei einem RAW ohne JPG wird die Aufnahmezeit direkt aus dessen EXIF-
  Daten gelesen).
- Beliebig viele frei definierte **Tags** pro Bild, jeweils als
  **Pflicht** oder **optional** festgelegt (siehe Abschnitt "Tags"
  unten) - inkl. Autovervollständigung aus bereits verwendeten Werten
  (sowohl aus früheren Läufen/der Datenbank als auch aus bereits in der
  aktuellen Sitzung eingegebenen Werten anderer Bilder).
- Erkennung von Dateien, deren Name bereits dem Zielformat
  `YYYYMMDD_ID(...)` entspricht (vermutlich aus einem früheren Lauf):
  vor der Bearbeitung kann per Häkchen pro Datei entschieden werden, ob
  sie erneut getaggt werden soll oder unverändert übersprungen wird
  (siehe Abschnitt "Bereits benannte Dateien" unten).
- Markieren von Bildern zum Löschen (erst nach abschliessender Bestätigung
  wirksam).
- Prüfung auf vollständig ausgefüllte Pflicht-Tags, bevor die
  Bearbeitung abgeschlossen werden kann.
- Vollständige, explizite Vorschau aller geplanten Löschungen und
  Umbenennungen vor dem finalen Bestätigen.
- Tastatursteuerung: ENTER/Pfeil rechts (speichern & weiter), Pfeil
  links, DELETE, CTRL+Z (Undo) - sowie
  gleichwertige Buttons für alle Aktionen (falls der Tastaturfokus in
  einem Eingabefeld liegt, fangen die Pfeiltasten dort sonst den
  Textcursor ab).
- Automatische Umbenennung nach dem Schema
  `YYYYMMDD_ID[_PFLICHTTAG1][_PFLICHTTAG2...][_OPTIONALERTAG...]`, in
  der Reihenfolge, in der die Tags definiert wurden. Leere Felder werden
  komplett weggelassen, nicht durch einen Platzhalter ersetzt. Die
  ID-Vergabe erfolgt getrennt pro Aufnahmetag, die Anzahl führender
  Nullen passt sich dynamisch der Anzahl der Bilder an diesem Tag an
  (z.B. `1`..`9` bei 9 Bildern, `01`..`15` bei 15 Bildern).
- Globale SQLite-Datenbank für bereits verarbeitete Fotos und alle
  definierten Tags (dient als Basis für spätere Erweiterungen wie
  Suche, Statistiken oder Kartenansicht).

## Bereits benannte Dateien

Enthält der Importordner Dateien, deren Name bereits dem Zielformat
`YYYYMMDD_ID(...)` entspricht (z.B. weil sie aus einem früheren Lauf
dieses Tools stammen oder aus einem anderen Ordner dorthin kopiert
wurden), erscheint nach der Übersicht ein zusätzlicher Dialog. Dort kann
pro Datei per Häkchen entschieden werden (mit "Alle anhaken" /
"Alle abhaken"-Buttons für die schnelle Massenauswahl):

- **Häkchen gesetzt:** Die Datei wird wie jedes andere Bild ganz normal
  in die Bearbeitung übernommen (Tags erfassen, ggf. löschen,
  umbenennen).
- **Kein Häkchen (Standard):** Die Datei wird komplett übersprungen -
  weder umbenannt noch gelöscht noch in der Datenbank gespeichert.
  Ihre bereits vergebene ID wird dabei aber berücksichtigt: neue Bilder
  mit demselben Aufnahmedatum (aus dem Dateinamen der übersprungenen
  Datei) erhalten automatisch anschliessende IDs, statt wieder bei 1 zu
  beginnen - so entstehen keine ID-Kollisionen im selben Ordner.

**ID-Eindeutigkeit über mehrere Läufe/Ordner hinweg:** Die
ID-Fortsetzung funktioniert nicht nur innerhalb desselben gescannten
Ordners, sondern automatisch über die gesamte Datenbank hinweg. Beim
Start wird zusätzlich zur Ordner-Erkennung auch die höchste bereits in
der Datenbank vergebene ID pro Aufnahmetag ermittelt (unabhängig davon,
aus welchem Ordner die Fotos ursprünglich importiert wurden oder ob sie
inzwischen verschoben/archiviert wurden). Werden also an unterschiedlichen
Tagen Fotos vom selben Aufnahmedatum in unterschiedliche Ordner
importiert, schliessen die IDs trotzdem nahtlos aneinander an - jede ID
wird pro Aufnahmetag garantiert nur einmal vergeben.

## Tags: Pflicht vs. optional

Jeder Tag wird beim Erstellen der Datenbank (im Startfenster über "Neue
Datenbank erstellen...", siehe unten) als **Pflicht** oder **optional**
definiert:

- **Pflicht-Tags** (z.B. "Loktyp", "Loknummer") müssen für jedes Bild
  ausgefüllt werden. Die Bearbeitung kann erst abgeschlossen werden,
  wenn alle Pflicht-Tags an allen behaltenen Bildern ausgefüllt sind
  (fehlt etwas, wird automatisch das erste betroffene Bild angezeigt).
  Pflicht-Tags werden automatisch, ohne Rückfrage, in den Dateinamen
  aufgenommen.
- **Optionale Tags** (z.B. "Wetter", "Standort") dürfen leer bleiben.
  Beim Abschliessen der Bearbeitung fragt das Programm **einmalig**
  (nicht pro Bild) für **jeden definierten optionalen Tag** - auch wenn
  er in diesem Durchlauf für kein einziges Bild ausgefüllt wurde - ob
  dieser grundsätzlich zusätzlich in die Dateinamen übernommen werden
  soll, oder ob er nur in der Datenbank gespeichert werden soll.

Die Reihenfolge, in der Tags definiert werden, bestimmt auch ihre
Reihenfolge im späteren Dateinamen sowie in der Eingabemaske.

Wird eine Datenbank ohne Tags verwendet (z.B. über "Datenbank
auswählen" mit einer bestehenden, noch leeren `.db`-Datei), funktioniert
die Anwendung trotzdem - Dateien werden dann nur nach Datum und
laufender Nummer benannt.

## Früh abschliessen (nur bereits bearbeitete Bilder)

Neben "Bearbeitung abschliessen" gibt es den Button
**"Früh abschliessen (nur bereits bearbeitete Bilder)"**. Er verarbeitet
nur die Bilder, bei denen bereits mindestens einmal gespeichert wurde
oder die zum Löschen markiert wurden. Bilder, die noch komplett
unberührt sind (keine Tags gesetzt, nicht zum Löschen markiert), bleiben
unverändert im Ordner liegen - sie werden weder umbenannt noch gelöscht
noch in der Datenbank gespeichert.

Das ist nützlich, wenn man eine Bearbeitungssitzung vorzeitig beenden
möchte, ohne den Rest "notdürftig" durchklicken zu müssen: Der Ordner
kann später einfach erneut mit `twintag` geöffnet werden, wobei die
noch unbearbeiteten Bilder (unter ihrem ursprünglichen Namen) ganz normal
wieder zur Bearbeitung erscheinen.

Sind alle Pflicht-Tags an den bereits bearbeiteten Bildern vollständig
ausgefüllt, funktioniert "Früh abschliessen" genauso wie der normale
Abschluss (inkl. Vorschau und Bestätigung) - nur eben nur für die
Teilmenge der bereits bearbeiteten Bilder.

## Voraussetzungen

- **Python 3.12** oder neuer (nur für die Installation aus dem
  Quellcode - die vorgebauten Pakete unten brauchen das nicht)
- **[exiftool](https://exiftool.org/)** muss installiert und im `PATH`
  verfügbar sein, damit Aufnahmezeiten aus den JPG-Dateien gelesen werden
  können. Ist exiftool nicht verfügbar, zeigt das Programm beim Start
  eine deutliche Warnung und verwendet für ALLE Bilder automatisch das
  Dateisystem-Datum als Fallback (kann z.B. beim Kopieren von einer
  Speicherkarte ungenau sein, da dann das Kopierdatum statt des
  Aufnahmedatums verwendet wird).
  - Linux (Debian/Ubuntu/Arch): `sudo apt install libimage-exiftool-perl`
    bzw. `sudo pacman -S perl-image-exiftool`
  - macOS (Homebrew): `brew install exiftool`
  - Windows: Installer von <https://exiftool.org/> herunterladen. Die
    heruntergeladene Datei heisst oft `exiftool(-k).exe` - sie muss in
    `exiftool.exe` umbenannt und in einen PATH-Ordner gelegt werden,
    sonst wird sie nicht gefunden.

  Ist exiftool vorhanden, aber die Aufnahmezeit wird trotzdem nicht
  erkannt: das Programm probiert automatisch die EXIF-Felder
  `DateTimeOriginal`, `CreateDate` und `ModifyDate` (in dieser
  Reihenfolge) - manche Kameras/Apps befüllen nur eines davon. Enthält
  eine Datei keines dieser Felder (z.B. weil die EXIF-Daten beim
  Exportieren/Bearbeiten entfernt wurden), wird ebenfalls auf das
  Dateisystem-Datum zurückgegriffen. Zum manuellen Prüfen einer
  einzelnen Datei: `exiftool -DateTimeOriginal -CreateDate -ModifyDate DATEI.jpg`

## Installation (fertige Pakete)

Am einfachsten über ein vorgebautes Paket - kein Python nötig (exiftool
siehe oben bleibt aber in jedem Fall sinnvoll):

- **Linux:** `TwinTag-<version>-x86_64.AppImage` von der Releases-Seite
  laden, ausführbar machen und starten:

  ```bash
  chmod +x TwinTag-*-x86_64.AppImage
  ./TwinTag-*-x86_64.AppImage
  ```

- **Windows:** `TwinTag-<version>-Setup.exe` herunterladen und
  ausführen. Der Installer bringt `exiftool.exe` gleich mit.

- **macOS:** `TwinTag-<version>-<arch>.dmg` herunterladen, öffnen und
  `TwinTag.app` nach `/Applications` ziehen. Das DMG ist nicht
  notariell beglaubigt - beim ersten Start die App per Rechtsklick ->
  *Öffnen* freigeben (Gatekeeper-Warnung). exiftool ist hier bereits
  eingebettet.

Wie diese Pakete gebaut werden (auch ohne eigenen Windows- oder
Mac-Rechner, per GitHub Actions), steht in
[`packaging/README.md`](packaging/README.md).

## Installation aus dem Quellcode

Im Projektverzeichnis (dort, wo `pyproject.toml` liegt):

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install .
```

Alternativ ohne Installation als Paket, nur mit den Abhängigkeiten:

```bash
pip install -r requirements.txt
```

## Nutzung

Nach der Installation über `pip install .` steht der Befehl `twintag`
zur Verfügung - ganz ohne Argumente oder Optionen:

```bash
twintag
```

Das öffnet das Startfenster (Hub) mit drei Aktionen:

1. **"Datenbank auswählen"** öffnet einen "Datei öffnen"-Dialog zur
   Auswahl einer bestehenden Datenbankdatei (`.db` oder `.sqlite`). Zum
   Anlegen einer neuen Datenbank dient ausschliesslich "Neue Datenbank
   erstellen..." (siehe nächster Punkt) - so ist auch die Tag-Definition
   sichergestellt.
2. **"Neue Datenbank erstellen..."** öffnet einen Dialog, in dem sowohl
   der Datenbankpfad als auch beliebig viele Tags (Name + Pflicht/
   Optional) angegeben werden können (siehe Abschnitt "Tags" oben).
   Tags können über "+ Tag hinzufügen" ergänzt und über das "X" neben
   einer Zeile wieder entfernt werden, bevor auf "Erstellen" geklickt
   wird. Die neu erstellte (oder ergänzte) Datenbank wird danach
   automatisch als aktive Datenbank übernommen - eine separate Auswahl
   ist nicht mehr nötig.
3. **"Ordner importieren..."** (erst aktiv, sobald eine Datenbank
   gewählt wurde) öffnet einen Ordner-Dialog und startet danach die
   gewohnte Bearbeitung (siehe Ablauf unten) in einem eigenen Fenster.
   Das Startfenster bleibt dabei offen - es können so nacheinander
   mehrere Ordner importiert werden, ohne TwinTag neu zu starten. Die
   Checkbox "Unterordner mit einbeziehen" bezieht beim Import auch
   Unterordner mit ein.

Ohne Installation als Paket kann die Anwendung auch direkt gestartet
werden (aus dem Projektverzeichnis, oberhalb von `twintag/`):

```bash
python -m twintag.main
```

### Ablauf

0. Datenbank auswählen (oder neu erstellen) und Ordner importieren wie
   oben beschrieben.
1. Der angegebene Ordner wird gescannt. Eine Übersicht zeigt die Anzahl
   gefundener JPG-, RAW-Dateien, erkannter Bilder, nicht unterstützter
   Dateien sowie bereits im Zielformat benannter Dateien. Erst nach
   Bestätigung geht es weiter.
2. Falls bereits im Zielformat benannte Dateien gefunden wurden: Dialog
   mit einem Häkchen pro Datei, ob sie erneut getaggt werden soll (siehe
   Abschnitt "Bereits benannte Dateien" oben).
3. Für jedes verbleibende Bild werden alle definierten Tags als
   Eingabefelder angezeigt (Pflicht-Tags mit "*" markiert), mit
   Autovervollständigung aus DB- und Sitzungswerten. Alternativ kann das
   Bild zum Löschen markiert werden. Tastatursteuerung bzw.
   gleichwertige Buttons:

   | Taste          | Aktion                                    |
   |----------------|---------------------------------------------|
   | ENTER / Pfeil rechts | speichern & nächstes Bild              |
   | Pfeil links    | vorheriges Bild (speichert offene Eingaben ebenfalls) |
   | DELETE         | Bild zum Löschen markieren & nächstes Bild (wie beim Speichern) |
   | CTRL+Z         | letzte Aktion rückgängig machen (Wert UND Position) |

   Zusätzlich gibt es den Button **"Tags von vorherigem Bild übernehmen
   & Speichern"**: übernimmt alle Tag-Werte des vorherigen Bildes 1:1,
   speichert direkt und wechselt zum nächsten Bild - praktisch, wenn
   mehrere aufeinanderfolgende Fotos dieselben Tag-Werte haben sollen
   (z.B. mehrere Bilder derselben Lok). Zum Löschen markierte Bilder
   werden dabei übersprungen: die Werte stammen immer vom letzten
   davorliegenden Bild, das nicht zum Löschen markiert ist. Beim ersten
   Bild (bzw. wenn es davor kein behaltenes Bild gibt) ist der Button
   wirkungslos.

4. Beim Abschliessen der Bearbeitung ("Bearbeitung abschliessen" oder am
   Ende der Liste) wird zunächst geprüft, ob alle Pflicht-Tags an allen
   behaltenen Bildern ausgefüllt sind. Falls nicht, wird das erste
   betroffene Bild angezeigt und die Bearbeitung kann nicht fortgesetzt
   werden, bis alles vervollständigt ist.
5. Wurden optionale Tags verwendet, wird einmalig pro Tag-Typ gefragt,
   ob dieser in die Dateinamen übernommen werden soll.
6. Es folgt eine vollständige, explizite Vorschau aller geplanten
   Löschungen und Umbenennungen (alt → neu, je Datei). Erst nach dieser
   Bestätigung werden Dateien tatsächlich verändert.
7. Reihenfolge der finalen Verarbeitung: zuerst werden markierte Dateien
   gelöscht, danach werden IDs pro Aufnahmetag vergeben (ggf.
   anschliessend an bereits vorhandene, übersprungene Dateien desselben
   Tages), anschliessend werden JPG und zugehöriges RAW gemeinsam
   umbenannt und die Datenbank aktualisiert.

## Projektstruktur

```
twintag/
├── main.py                        # Einstiegspunkt (twintag) - öffnet das Startfenster
├── gui/
│   ├── launcher_window.py         # Startfenster/Hub: Datenbank wählen/erstellen, Ordner importieren
│   ├── create_db_dialog.py        # Dialog: neue Datenbank + Tags anlegen
│   ├── edit_window.py             # Bearbeitungsfenster für einen Ordner (Workflow-Steuerung)
│   ├── image_viewer.py            # Bildanzeige + dynamische Tag-Felder
│   ├── dialogs.py                 # Übersicht, Zusammenfassung, Tag-Dateinamen-Dialog
│   └── theme.py                   # Dark-Theme-Stylesheet (QSS)
├── database/
│   ├── database.py                # SQLite-Zugriff (Schema, CRUD)
│   └── models.py                  # Persistente Datenmodelle
├── image_processing/
│   ├── scanner.py                 # Ordner-Scan, JPG/RAW-Paarerkennung
│   ├── exif_reader.py             # Aufnahmezeit über exiftool, RAW-Vorschaubild-Extraktion
│   └── renamer.py                 # ID-Vergabe, Validierung, Umbenennung, Löschen
└── models/
    └── image_pair.py              # Laufzeit-Datenmodell (im Speicher)
```

Das Startfenster (`launcher_window.MainWindow`) ist bewusst als
erweiterbarer Hub aufgebaut: weitere Aktionen (z.B. eine Such-/
Statistikansicht über bereits erfasste Fotos) lassen sich hier später
als weitere Karten/Buttons ergänzen, ohne den bestehenden Ablauf
umzubauen. Aktuell sind "Datenbank auswählen", "Neue Datenbank
erstellen..." und "Ordner importieren" umgesetzt.

Wie daraus fertige Installationspakete (AppImage, Windows-Installer,
macOS-DMG) gebaut werden, steht separat in
[`packaging/README.md`](packaging/README.md).

## Datenbankschema

**tags**

| Feld        | Beschreibung                                          |
|-------------|---------------------------------------------------------|
| id          | Primärschlüssel                                          |
| name        | Tag-Bezeichnung (eindeutig), z.B. "Loktyp", "Wetter"     |
| required    | 1 = Pflicht-Tag, 0 = optionaler Tag                      |
| usage_count | Häufigkeit der Verwendung                                |
| last_used   | Zeitpunkt der letzten Verwendung                         |

**photos**

| Feld                | Beschreibung                                   |
|---------------------|-------------------------------------------------|
| id                  | Primärschlüssel                                  |
| original_jpg_name   | ursprünglicher JPG-Dateiname (von der Kamera), NULL bei RAW ohne JPG |
| original_raw_name   | ursprünglicher RAW-Dateiname, NULL falls kein RAW vorhanden |
| original_jpg_path   | ursprünglicher JPG-Pfad (vor dem Umbenennen), NULL bei RAW ohne JPG |
| original_raw_path   | ursprünglicher RAW-Pfad, NULL falls kein RAW vorhanden |
| new_filename        | neuer Basisdateiname (ohne Endung)               |
| current_jpg_path    | vollständiger, aktueller JPG-Pfad (nach dem Umbenennen), NULL bei RAW ohne JPG |
| current_raw_path    | vollständiger, aktueller RAW-Pfad, NULL falls kein RAW vorhanden |
| capture_datetime    | ermittelte Aufnahmezeit                          |
| created             | Zeitpunkt der Verarbeitung                       |

**photo_tags**

| Feld                 | Beschreibung                                          |
|----------------------|--------------------------------------------------------|
| id                   | Primärschlüssel                                         |
| photo_id             | Fremdschlüssel auf photos                               |
| tag_id               | Fremdschlüssel auf tags                                 |
| value                | eingegebener Wert für diesen Tag an diesem Foto         |
| include_in_filename  | ob der Wert tatsächlich in den Dateinamen übernommen wurde |

Gelöschte Bilder werden **nicht** in der Datenbank gespeichert.

## Bekannte Einschränkungen dieser ersten Version

- Keine Suche, Statistik- oder Kartenansicht (durch das Datenbankschema
  aber für spätere Erweiterungen vorbereitet).
- RAW-Dateien ohne zugehöriges JPG werden getaggt/umbenannt/gelöscht wie
  jedes andere Bild; die Vorschau stammt dabei aus dem in der RAW-Datei
  eingebetteten Kamera-JPEG (per exiftool extrahiert, nur im Speicher) -
  das ist die kamerainterne Vorschau, nicht das Ergebnis eines eigenen
  RAW-Konverters, für die Bearbeitung aber ausreichend. Ohne exiftool
  oder falls die Datei kein eingebettetes Vorschaubild enthält,
  erscheint stattdessen ein Hinweistext.
- Unter Linux gibt es kein zuverlässiges Dateierstellungsdatum im
  Dateisystem; als Fallback wird dort die letzte Änderungszeit verwendet.
- Tags können aktuell nur beim Erstellen der Datenbank angelegt werden
  (Startfenster "Neue Datenbank erstellen..."), nicht direkt in der
  Bearbeitungsansicht selbst.
