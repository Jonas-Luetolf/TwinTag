# TwinTag

GUI-Anwendung (PySide6) zum Sortieren, Taggen und Umbenennen von Fotos:
JPG+RAW-Paare, einzelne JPGs und einzelne RAWs (ohne zugehöriges JPG)
werden alle unterstützt. Ursprünglich für Eisenbahn-Trainspotting
entstanden, aber komplett generisch: alle Bild-Attribute laufen über
ein frei definierbares Tag-System, es gibt keine fest einprogrammierten
Felder.

Lies `README.md` für die vollständige Nutzerdokumentation
(Funktionsumfang, Workflow, Datenbankschema). Diese Datei hier ist für
die Arbeit AM Code gedacht: Architektur, Konventionen, bekannte
Stolperfallen.

## Ausführen

```bash
pip install --break-system-packages -q --no-build-isolation --force-reinstall --no-deps -e .
twintag
```

`twintag` nimmt keine Kommandozeilenargumente entgegen (die frühere
CLI mit `--db`/`--folder`/`--recursive` sowie das separate
`twintag-setup`-Skript wurden bewusst entfernt - alles läuft über die
GUI). Systemabhängigkeit: `exiftool` muss im PATH sein, sonst fällt die
Aufnahmezeit-Erkennung auf das Dateisystem-Datum zurück (Warnung beim
Start, kein Fehler).

Es gibt **keine automatisierte Test-Suite**. Verifikation erfolgt durch
manuelles Durchklicken oder durch Offscreen-Skripte:

```bash
QT_QPA_PLATFORM=offscreen python3 -c "..."
```

Dabei müssen alle modalen `.exec()`-Aufrufe (QMessageBox, eigene
Dialoge) per Monkeypatch überschrieben werden, sonst blockiert das
Skript (kein echter Event-Loop läuft). Beispielmuster, siehe auch
laufende Sessions in der Git-Historie/PR-Beschreibungen:

```python
from PySide6.QtWidgets import QApplication, QMessageBox
from twintag.gui.dialogs import OverviewDialog, SummaryDialog

app = QApplication([])
OverviewDialog.exec = lambda self: OverviewDialog.Accepted
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)
SummaryDialog.exec = lambda self: SummaryDialog.Accepted
```

`QTimer.singleShot(0, ...)`-Aufrufe feuern nur, wenn die Event-Loop
mindestens einmal tickt - nach dem Erzeugen des Fensters
`app.processEvents()` aufrufen (z.B. bevor `start_tab.folder_import_requested`
per Hand emittiert wird), sonst bleibt `editing_panel.pairs` leer.

## Paketierung / Build

Alles unter `packaging/` (Details: `packaging/README.md`). Basis ist
PyInstaller (`packaging/twintag.spec`, gemeinsam fuer alle Plattformen,
onedir, `console=False`, viele ungenutzte Qt-Module in `EXCLUDES`).

- Linux: `packaging/linux/build_appimage.sh [--with-exiftool]`
  -> `dist/TwinTag-<version>-x86_64.AppImage`
- Windows: `packaging/windows/build_windows.ps1` (braucht Inno Setup)
  -> `dist/TwinTag-<version>-Setup.exe`
- macOS: `packaging/macos/build_dmg.sh` (nur auf einem Mac, braucht Xcode
  Command Line Tools) -> `dist/TwinTag-<version>-<arch>.dmg` mit
  `TwinTag.app`. Der `BUNDLE`-Block in `twintag.spec` greift nur auf
  macOS; DMG via `hdiutil`, Ad-hoc-`codesign` (keine Notarisierung).
  exiftool wird hier **immer** eingebettet (kein `--with-exiftool`-Opt-out
  wie bei Linux/Windows) - eine per Finder gestartete `.app` erbt den
  Shell-PATH nicht und findet ein extern via Homebrew installiertes
  exiftool daher nie.
- CI: `.github/workflows/build.yml` baut alle drei bei Tag `v*` bzw.
  manuell (macOS-Job auf `macos-15` = arm64 - `macos-14` wurde von
  GitHub am 2.11.2026 retiriert, bei künftigen macOS-Runner-
  Retirements das Label hier und im Workflow synchron aktualisieren).

Der Runtime-Hook `packaging/rthook_path.py` (in `twintag.spec` als
`runtime_hooks` eingebunden) legt beim Start das Verzeichnis der Binary
vor den `PATH`, damit das neben die Binary gelegte `exiftool` gefunden
wird - auf macOS der einzige Weg (kein Installer).

Version kommt aus `twintag.__version__`. Icons in `packaging/icons/`
(aus `twintag.svg` generiert). `*.spec` ist per `.gitignore` ausgenommen
fuer genau diese Datei.

## Architektur

Ein Hauptfenster mit drei Tabs (`QTabWidget`), alle bleiben die
ganze Laufzeit über erzeugt und am Leben - nichts wird pro Sitzung neu
konstruiert:

```
main.py
  └─ gui/main_window.py  MainWindow
       ├─ Tab "Start"        gui/start_tab.py      StartTab
       │     ├─ select_database()   → Database öffnen/anlegen (ohne Tags)
       │     ├─ create_database()   → CreateDatabaseDialog → Database + Tags anlegen
       │     └─ import_folder()     → Ordner wählen → folder_import_requested-Signal
       │                                                     │
       │                                                     ▼
       ├─ Tab "Taggen" (QStackedWidget mit zwei Seiten)
       │   Übersicht         gui/gallery_tab.py    GalleryTab
       │     (Kachelansicht aller Bilder der aktuellen Sitzung;
       │      Doppelklick/„Batch benennen“ → Signale an MainWindow)
       │
       │   Einzelbild        gui/editing_panel.py  EditingPanel
             (Bild-für-Bild-Erfassung; eine Instanz, wiederverwendet für
              jede Sitzung über start_session(), nicht pro Ordner neu erzeugt)
```

- Dritter Tab **"Datenbank"** (`gui/inspector_tab.py`, `InspectorTab`):
  Ansicht der geladenen DB (Ordner, Suche, Filter-Seitenleiste,
  Existenzprüfung). Filter sind facettiert: jeder Abschnitt zeigt nur
  Werte der Bilder, die zu allen ANDEREN Filtern passen. Wurzel ist der Ordner der DB-Datei. Gespeicherte
  Pfade sind nicht verlässlich (absolut aus der GUI, relativ in älteren
  DBs, Ordner werden verschoben), daher sucht
  `image_processing/locator.py` per Dateiname unterhalb der Wurzel.
  Namen werden in Unicode-NFC verglichen (macOS-Laufwerke liefern "ü"
  auch zerlegt); neue Namensvergleiche müssen das ebenso tun. `._*`-Dateien
  (macOS-Metadaten) ignorieren Index und Scanner
  (`scanner.is_metadata_file`).
  Die Suche läuft in einem Worker-Thread (SQLite wird nur auf dem
  GUI-Thread gelesen). Geplant: Tags umbenennen, neu taggen.
  "Nicht erfasst": Bildpaare ohne DB-Eintrag; der Import läuft über
  `import_requested` → `start_session(..., only=Dateien)`, damit bereits
  erfasste Bilder nie doppelt in die DB kommen.
  Schreibzugriffe: "Pfade reparieren" (`locator.find_repairs` →
  `Database.backup()` + `update_current_paths()`; mehrdeutige und
  fehlende Dateien bleiben unverändert) und "dieguten importieren"
  (`locator.match_exports` → Tabelle `photo_exports`).
  Bilder in `dieguten`-Ordnern (`scanner.EXPORT_FOLDER`, vorerst fest,
  später Einstellung) gelten nie als Originale: der Index führt sie
  getrennt, rekursive Scans überspringen sie. Bearbeitungsdateien
  (`.xmp`/`.rrdata`) werden nur angezeigt; sie entstehen beim Nutzer
  erst nach dem Taggen. Wer später aus der DB heraus umbenennt, muss
  sie und die Exporte mitbehandeln.

- Getaggt wird immer von der Übersicht aus: sie öffnet die
  Einzelbild-Seite, "◀ Übersicht"/Esc (`close_editor()`, übernimmt die
  Eingaben) führt zurück. Abgeschlossen wird über die Übersicht oder die
  Nachfrage beim letzten Bild.
  `editor_requested` holt die Einzelbild-Seite nach vorne, wenn beim
  Abschließen Pflicht-Tags fehlen. Im Folgenden meint "Bearbeiten-Tab"
  diese Einzelbild-Seite.

- `MainWindow._connect_signals()` ist die einzige Stelle, die die
  Tabs verdrahtet (keine Tab-übergreifende Logik in den Tabs selbst).
  Nur **eine Sitzung** (ein Ordner) ist je aktiv -
  `StartTab.set_import_enabled(False, ...)` sperrt "Ordner
  importieren", solange `EditingPanel.has_active_session` wahr ist;
  `EditingPanel.session_finished` (Signal) hebt die Sperre wieder auf.
  Dieselbe Sperre gilt für die beiden Datenbank-Knöpfe: ein Wechsel
  schließt die Verbindung, in die die Sitzung am Ende schreibt.
- **`EditingPanel`** (editing_panel.py, ~650 Zeilen, die größte Datei)
  ist die eigentliche Tagging-Oberfläche: Scan → Übersicht → Bild-für-
  Bild taggen → Abschluss-Validierung → Umbenennen/Löschen/DB-Schreiben.
  `start_session(db, folder, recursive)` füllt `self.pairs`, zeigt
  aber absichtlich noch kein Bild - das übernimmt je nach Einstieg
  `jump_to_index()` (Doppelklick auf eine Kachel), `start_walkthrough()`
  ("Bearbeitung starten" in der Übersicht) oder `start_batch(pairs)`
  ("Batch benennen": Tags des ersten Bildes werden nach dem Speichern
  per `save_and_next()`/`_finish_batch()` auf alle anderen `pairs`
  übernommen, danach zurück zur Übersicht über das `batch_finished`-Signal).
  Während des Batch-Modus bleibt Löschen (`mark_delete_current()`)
  absichtlich aktiv (nur Vor/Zurück/"Tags von vorherigem übernehmen"
  sind gesperrt) - es wirkt dort nur auf das gerade gezeigte (erste)
  Batch-Bild und navigiert nicht weg. Es gibt bewusst **kein Undo**:
  "Löschen" und "Nur JPG" sind Umschalter (nochmal drücken hebt auf),
  `mark_pairs_deleted(pairs, deleted)` ebenso für die Mehrfachauswahl
  (Entf) in `GalleryTab`.
  `toggle_jpg_only_current()` ("Nur JPG") setzt `ImagePair.drop_raw`;
  wie Löschen nur vorgemerkt, die RAW-Datei wird erst beim Abschließen
  gelöscht (`renamer.delete_dropped_raws()`, vor dem Umbenennen).
  `export_current()` (Button "Exportieren..." in `ImageViewer`, neben
  "Öffnen") verschiebt das aktuelle Paar (JPG UND
  RAW zusammen, via `QFileDialog.getSaveFileName` + `shutil.move`) an
  einen frei gewählten Ort und entfernt es sofort aus `self.pairs` -
  für Bilder, die man behalten, aber nicht umbenennen/löschen/in die
  DB aufnehmen will. NICHT rückgängig machbar (echte
  Dateisystemänderung, kein reiner In-Memory-Zustand) und im
  Batch-Modus gesperrt (würde `self.pairs` während des Batchs ändern).
- **`GalleryTab`** zeigt `EditingPanel.pairs` als Kacheln
  (`QListWidget` im IconMode). Einzel-/Strg-/Umschalt-Klick wählt aus
  (für Batch-Tagging), Doppelklick positioniert nur den Cursor in
  `EditingPanel` und wechselt den Tab - der normale Durchklick-Ablauf
  läuft von dort unverändert weiter. Entf mit ≥1 ausgewählten Kacheln
  markiert alle direkt zum Löschen (`delete_requested`-Signal →
  `MainWindow` → `EditingPanel.mark_pairs_deleted()`), ohne den
  Bearbeiten-Tab zu öffnen. Status-Badge (getaggt/zum Löschen
  markiert) via `gui/thumbnails.py` (`compose_badge`), immer auf dem
  GUI-Thread angewendet.
  - **Thumbnails laden im Hintergrund** (`gui/thumbnail_loader.py`,
    `ThumbnailLoader`): ein `QThreadPool` mit wenigen Worker-Threads
    dekodiert pro Bild ein `QImage` (`thumbnails.load_full_image` +
    `make_thumbnail_image` - für ein RAW ohne JPG inkl. exiftool-
    Subprozessaufruf). `GalleryTab.refresh()` zeigt Kacheln sofort mit
    Platzhalter-Icon und ruft `ThumbnailLoader.submit()` pro noch
    fehlendem Bild auf; `thumbnail_ready(pair_id, QImage|None)` kommt
    threadsicher auf dem GUI-Thread zurück (Qt verbindet das automatisch
    als Queued Connection, da Signal-Objekt und Slot in verschiedenen
    Threads leben), dort erst wird aus dem `QImage` ein `QPixmap`
    gebaut und das Badge aufgemalt. **Wichtig:** `QPixmap` ist NICHT
    threadsicher - Worker-Threads dürfen ausschließlich `QImage`
    anfassen, nie `QPixmap`/`QWidget`. Ein Fortschrittsbalken
    (`QProgressBar`) zeigt den Ladefortschritt; `_in_flight`
    verhindert doppelte Submits für dasselbe Bild bei mehrfachem
    `refresh()` (z.B. schnelles Tab-Wechseln), während noch geladen wird.
    Das ist eine bewusste, eng begrenzte Ausnahme von der
    "Kein Threading"-Konvention (siehe Code-Stil) - ohne sie blockiert
    das Laden vieler Vorschaubilder (insbesondere RAW-exiftool-Aufrufe)
    die gesamte Oberfläche, auch den "Bearbeiten"-Tab.
- Die Tabs sind bewusst als **Hub mit Platz für weitere
  Aktionen** gebaut (Kommentare in `_build_ui` markieren wo). Geplant,
  aber NICHT implementiert: Statistikansicht.

### Datenfluss innerhalb einer EditingPanel-Sitzung

1. `scanner.scan_folder()` liefert `List[ImagePair]` (Laufzeit-Modell,
   NICHT die DB-Klasse `Photo`). JPG+RAW werden über identischen
   Dateinamen (ohne Endung) gepaart, sortiert nach `capture_datetime`.
   Ein `ImagePair` hat immer mindestens einen der beiden Pfade gesetzt,
   nie beide `None` - ein RAW ohne JPG ist ein normales `ImagePair` mit
   `jpg_path is None` (siehe `ImagePair.display_path`/`all_paths`),
   nicht mehr "nicht unterstützt". `ImageViewer` zeigt dafür die
   Vorschau aus dem in der RAW-Datei eingebetteten Kamera-JPEG
   (`exif_reader.extract_embedded_preview()`, per `exiftool -b
   -PreviewImage/-ThumbnailImage`, Bytes nur im Speicher, nie auf
   Platte) - Qt selbst kann CR2/CR3/ARW nicht direkt rendern. Ohne
   exiftool oder ohne eingebettetes Vorschaubild: Hinweistext statt
   Vorschau. `ImageViewer` cacht das volle Pixmap pro Paar
   (`_cached_pixmap_pair`, Identitätsvergleich), damit `resizeEvent()`
   nicht bei jedem Fenster-Resize erneut exiftool aufruft.
2. `scanner.detect_existing_format()` erkennt Dateien im Zielformat
   `YYYYMMDD_ID(...)` (Regex) - relevant für `AlreadyFormattedDialog`
   und die Offset-Berechnung (siehe unten).
3. Der Benutzer füllt `pair.tag_values: Dict[str, str]` über die
   dynamisch generierten Felder in `ImageViewer` (ein Feld pro
   `TagDefinition`).
4. `renamer.validate_required_tags()` prüft Pflichtfelder,
   `renamer.assign_ids_and_new_names()` vergibt IDs (dynamische
   führende Nullen, pro Aufnahmetag getrennt) und baut den Dateinamen:
   `YYYYMMDD_ID[_Pflichttag1][_Pflichttag2][_optionalerTag...]` - leere
   Felder werden weggelassen, kein Platzhalter.
5. `renamer.delete_marked_pairs()` / `rename_pairs_on_disk()` führen
   die Dateisystemänderungen aus. Reihenfolge ist bewusst: erst löschen,
   dann IDs vergeben, dann umbenennen.
6. `EditingPanel._finalize()` schreibt `Photo`- und `PhotoTag`-Zeilen in
   die DB und leert danach `self.pairs` (Sitzungsende, siehe
   `session_finished`-Signal).

`EditingPanel._prepare_capture_datetimes()` (vor Schritt 4, direkt vor
`assign_ids_and_new_names()`) und `_finalize()` (Schritte 5+6) zeigen
dabei je einen `gui.dialogs.ProgressDialog` - beides kann für viele
Bilder spürbar dauern (exiftool-Aufrufe für noch nicht angezeigte
Paare bzw. Datei-I/O + DB-Schreiben) und lief vorher unsichtbar
blockierend durch. `delete_marked_pairs()`/`rename_pairs_on_disk()`
nehmen dafür ein optionales `on_progress(done, total)`. Wie beim
Thumbnail-Fortschrittsbalken **kein eigener Thread** (anders als
`ThumbnailLoader` - hier gibt es keinen Grund, währenddessen etwas
anderes im Tool zu tun, der Vorgang MUSS erst fertig werden): die
Schleifen rufen `ProgressDialog.set_progress()` auf, das intern
`QApplication.processEvents()` aufruft, damit der Balken trotzdem malt
statt das Fenster einzufrieren. `_finalize()` schließt den Dialog in
einem `finally`-Block, auch wenn `OSError` (Löschen/Umbenennen
fehlgeschlagen) auftritt.

### ID-Eindeutigkeit über mehrere Ordner/Sitzungen hinweg

`EditingPanel._compute_db_date_offsets()` liest **alle** bisher in der DB
gespeicherten `Photo.new_filename`-Werte, parst sie mit
`detect_existing_format()` und ermittelt pro Aufnahmedatum die höchste
vergebene ID - unabhängig davon, aus welchem Ordner sie stammen. Neue
IDs schließen daran an. Das ist notwendig, weil die Datenbank global
ist, aber pro Import nur ein Ordner gescannt wird - ohne diesen
DB-weiten Check würden zwei getrennte Importe vom selben Tag
kollidierende IDs bekommen (siehe Git-Historie: das war ein echter Bug).

## Das Tag-System (Kernkonzept)

Es gibt **keine festen Spalten** wie früher "Loktyp"/"Loknummer" mehr.
Alles läuft über:

- `database.models.TagDefinition` (id, name, `required: bool`,
  usage_count, last_used) - Definitionsreihenfolge = Dateinamen-Reihenfolge.
- `database.models.PhotoTag` - Wert + `include_in_filename` pro Foto.
- `models.image_pair.ImagePair.tag_values: Dict[str, str]` und
  `tag_include_in_filename: Dict[str, bool]` zur Laufzeit.

Pflicht-Tags landen **immer automatisch** im Dateinamen. Optionale Tags
werden **einmalig pro Tag-Typ** (nicht pro Bild!) beim Abschließen
abgefragt (`TagFilenameDialog`) - das gilt für ALLE definierten
optionalen Tags, nicht nur die in diesem Durchlauf benutzten (das war
mal ein Bugfix: vorher wurden nur "benutzte" Tags angeboten, was
unerwartet war).

Tags werden ausschließlich über `gui/create_db_dialog.py` angelegt
(GUI-Dialog mit dynamischen Zeilen: Name + "Pflicht"-Checkbox + "X"
zum Entfernen). Kein CLI-Weg mehr.

## Datenbank

SQLite, ein File pro "Sammlung", schemafrei erweiterbar via
`Database._migrate_schema()` (ALTER TABLE bei fehlenden Spalten - wichtig
bei Schemaänderungen: immer eine Migration ergänzen, nie nur
`_create_tables()` ändern, sonst brechen bestehende `.db`-Dateien).

Tabellen: `tags`, `photo_exports`, `photos` (mit `original_*_path` UND `current_*_path`
- letzteres wird erst nach dem Umbenennen befüllt), `photo_tags`.
Gelöschte Fotos werden nie in die DB geschrieben.

`current_*_path` ist relativ zum DB-Ordner (`/` als Trenner), außer für
Dateien außerhalb davon und noch nicht reparierte Alt-Einträge - also
nie direkt als Dateipfad benutzen (`Path(db.root) / wert` bzw. über den
Locator). `original_*_path` dokumentiert nur die Herkunft.

Alle `*_jpg_*`- und `*_raw_*`-Spalten in `photos` sind NULL-fähig (ein
Foto kann nur aus einem RAW ohne JPG bestehen). Das ist der einzige
bisherige Fall, in dem eine Migration keine reine `ALTER TABLE ADD
COLUMN` war: SQLite kann eine `NOT NULL`-Beschränkung nicht per
`ALTER TABLE` lockern, daher baut
`Database._relax_photos_jpg_not_null()` die Tabelle bei Bedarf neu auf
(rename → create → copy → drop, IDs bleiben erhalten). Für zukünftige
Beschränkungsänderungen (nicht nur neue Spalten) dasselbe Muster
verwenden.

## UI-Konventionen (theme.py)

Dark-Theme-QSS wird global via `app.setStyleSheet(STYLESHEET)` in
`main.py` gesetzt. Objektname-Konventionen, die das Stylesheet gezielt
anspricht - bei neuen Widgets wiederverwenden statt neue Regeln zu
erfinden:

- `QFrame#card` - abgerundetes Panel (Sektionen in Start-Tab/Viewer)
- `QLabel#heading` - fette Abschnittsüberschrift
- `QLabel#subtleLabel` / `QLabel#rowLabel` - gedämpfter Text (12px bzw.
  14px, für Formular-Zeilenbeschriftungen)
- `QPushButton#primaryButton` - Mint/Teal-Akzent für die Hauptaktion
- `QPushButton#dangerButton` - für destruktive Aktionen

**Falle:** Das globale `QPushButton`-Padding (`9px 22px`) drückt bei
`setFixedWidth()` auf kleine Buttons (z.B. das "X" zum Entfernen einer
Tag-Zeile) den Text unsichtbar zusammen. Bei schmalen Buttons
`setStyleSheet("padding: 4px;")` gezielt setzen.

**Falle:** `widget.setObjectName(...)` ändert das Aussehen nicht
automatisch - `widget.style().unpolish(widget); widget.style().polish(widget)`
danach aufrufen (siehe `start_tab.StartTab._apply_new_database`).

## Bekannte Qt-Fallstricke (bereits gelöst, nicht erneut einbauen)

1. **Tab-Vervollständigung**: `TagLineEdit` (image_viewer.py) fängt Tab
   in `event()`, NICHT in `keyPressEvent()`, ab. Qt behandelt Tab
   standardmäßig schon auf `QWidget.event()`-Ebene als
   Fokuswechsel-Anfrage (`focusNextPrevChild`), bevor `keyPressEvent()`
   je aufgerufen wird - ein Override von `keyPressEvent()` allein
   greift für Tab nie, wenn das Widget einen Fokus-Nachbarn hat.
2. **Pfeiltasten in Eingabefeldern**: QShortcut auf Fensterebene für
   Pfeil-links/rechts wird von QLineEdit/QComboBox intern für die
   Cursor-Bewegung verbraucht, wenn der Fokus dort liegt. Deshalb gibt
   es zusätzlich echte Buttons für jede Aktion (Navigation, Speichern,
   Löschen) - Tastenkürzel sind ein Komfort-Extra, nie der einzige
   Weg.
3. **Viewer nicht aktualisiert vor Programmablauf-Verzweigung**: Wenn
   Tag-Werte PROGRAMMATISCH gesetzt werden (nicht durch Tippen in ein
   sichtbares Feld) und das Fenster danach NICHT zu einem anderen Bild
   navigiert, muss `self._show_current()` explizit aufgerufen werden,
   bevor irgendein Code die Formularfelder ausliest (`_sync_fields_to_pair`
   liest immer die sichtbaren Feldwerte, nicht `pair.tag_values`
   direkt). Siehe `copy_tags_from_previous_and_next()` beim letzten
   Bild - das war ein echter Bug (Pflichtfeld-Warnung trotz gesetzter
   Werte).
4. **ImagePair ist eine `@dataclass` mit Default-`__eq__`**: Objekte mit
   zufällig gleichen Feldwerten vergleichen als gleich. Beim Suchen
   eines bestimmten Paares in einer Liste (z.B. um `current_index` zu
   setzen) IMMER Identität prüfen (`p is target`), nie `list.index()`
   oder `==`.
5. **`QShortcut`-Kontext in `EditingPanel`**: Alle Shortcuts dort
   (Pfeiltasten, Enter, Entf, Esc) brauchen explizit
   `setContext(Qt.WidgetWithChildrenShortcut)`. Der Default
   (`Qt.WindowShortcut`) würde sie im GESAMTEN `MainWindow` aktiv
   machen, also auch während der Start- oder Übersicht-Tab sichtbar
   ist - seit alle Tabs in einem einzigen Fenster leben, nicht
   mehr in eigenen `QMainWindow`-Instanzen wie früher, ist das kein
   theoretisches Problem mehr.
6. **Fenster größer als Bildschirm / Tab-Leiste oder Buttons abgeschnitten**:
   Früher setzte `_harmonize_tab_sizes()` für alle Tabs dieselbe große
   `minimumSize` (Maximum aller `sizeHint()`s, ~907x932) - das erzwang
   eine Fenster-Mindesthöhe über der Bildschirmhöhe, sodass beim
   Maximieren die Tab-Leiste und im schwebenden Fenster die Button-Zeile
   der Übersicht abgeschnitten wurden. Jetzt: Start-, Bearbeiten- und Datenbank-Tab
   stecken in einer `QScrollArea` (`MainWindow._scrollable()`), die
   Übersicht (Liste mit Stretch, Buttons darunter) nicht - ihre
   Mindestgröße ist klein. Die Startgröße wird auf den verfügbaren
   Bildschirm begrenzt. NICHT wieder eine große gemeinsame
   `minimumSize` setzen.

## Code-Stil

- Kommentare/Docstrings auf Englisch (knapp, nur das Wesentliche),
  Bezeichner (Variablen, Funktionen, Klassen) ebenfalls auf Englisch.
  Ausnahme: alle dem Benutzer angezeigten Strings (QLabel/QMessageBox/
  setToolTip/setWindowTitle-Texte, Button-Beschriftungen) bleiben
  Deutsch - das ist die Sprache der Anwendung, kein Kommentar.
- Dataclasses für Datenmodelle (`models/image_pair.py`,
  `database/models.py`), keine ORM.
- Kein Threading - `QTimer.singleShot(0, ...)` wird genutzt, um Arbeit
  nach dem ersten Event-Loop-Tick zu verschieben (z.B. damit ein Fenster
  sichtbar ist, bevor ein Dialog darüber erscheint). **Ausnahmen:**
  die Ordnersuche in `gui/inspector_tab.py` und `gui/thumbnail_loader.py` (`ThumbnailLoader`, s.o.) -
  dort explizit nötig, damit das Laden vieler Vorschaubilder nicht die
  komplette Oberfläche blockiert. Nicht als Präzedenzfall für weiteres
  Threading nehmen, ohne denselben Bedarf (spürbares Blockieren der
  GUI) zu haben. Für Vorgänge, die ohnehin erst fertig werden müssen,
  bevor irgendetwas anderes im Tool sinnvoll ist (siehe
  `gui.dialogs.ProgressDialog`, benutzt von `EditingPanel`s
  `_prepare_capture_datetimes()`/`_finalize()`), reicht dagegen ein
  `QApplication.processEvents()` pro Fortschrittsschritt auf dem
  GUI-Thread - kein Thread nötig, nur damit ein Fortschrittsbalken
  sichtbar mitläuft.
- Bei Änderungen an `renamer.py` oder `scanner.py`: beide Funktionen
  `assign_ids_and_new_names()` und `detect_existing_format()` müssen
  zueinander passen (derselbe Dateinamens-Regex), sonst erkennt der
  Scanner eigene Ausgaben nicht mehr wieder.
