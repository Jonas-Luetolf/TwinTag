# Packaging / Build

Dieser Ordner enthaelt alles, um TwinTag als **fertig installierbare
GUI-Anwendung** auszuliefern - ohne dass Endnutzer Python, pip oder eine
virtuelle Umgebung anfassen muessen.

| Ziel | Format | Skript | Status |
|------|--------|--------|--------|
| Linux (x86_64) | AppImage (portabel, keine Installation) | `linux/build_appimage.sh` | umgesetzt |
| Windows (x64) | Setup-`.exe` (Inno Setup) | `windows/build_windows.ps1` | umgesetzt |
| macOS | `.app` / `.dmg` | – | spaeter |

Gemeinsame Basis ist **PyInstaller** (`twintag.spec`): daraus entsteht je
Plattform ein onedir-Bundle in `dist/`, das anschliessend zu AppImage bzw.
Installer verpackt wird.

```
packaging/
├── twintag.spec              # gemeinsame PyInstaller-Spezifikation
├── requirements-build.txt    # nur zum Bauen (pyinstaller)
├── icons/                    # twintag.svg + daraus generierte .png/.ico
├── linux/
│   ├── build_appimage.sh
│   ├── AppRun
│   └── twintag.desktop
└── windows/
    ├── build_windows.ps1
    └── twintag.iss
```

## Voraussetzungen

Beide Builds brauchen **Python 3.12+** und Internetzugang (laden
`appimagetool` bzw. `exiftool`).

- Linux: `curl`, `tar`, sowie FUSE **oder** einfach die
  Umgebungsvariable `APPIMAGE_EXTRACT_AND_RUN=1` (setzt das Skript schon).
  Fuer den Betrieb ausserdem die ueblichen xcb-Bibliotheken (auf
  Desktop-Installationen vorhanden; die genaue Liste steht im
  CI-Workflow).
- Windows: **Inno Setup 6** (`ISCC.exe`), z.B.
  `winget install JRSoftware.InnoSetup`.

## Linux: AppImage bauen

```bash
packaging/linux/build_appimage.sh                 # ohne exiftool
packaging/linux/build_appimage.sh --with-exiftool # exiftool einbetten
packaging/linux/build_appimage.sh --clean         # build/ und dist/ vorher leeren
```

Ergebnis: `dist/TwinTag-<version>-x86_64.AppImage`. Ausfuehrbar machen und
starten:

```bash
chmod +x dist/TwinTag-*-x86_64.AppImage
./dist/TwinTag-*-x86_64.AppImage
```

`--with-exiftool` legt das Perl-Standalone-`exiftool` samt `lib/` ins
AppImage. Das braucht ein **System-`perl`** auf dem Zielrechner (auf den
meisten Linux-Desktops vorhanden). Ohne die Option - oder ohne perl -
faellt TwinTag auf das Dateisystem-Datum zurueck (Warnung beim Start,
kein Fehler). Alternativ installiert der Nutzer exiftool ueber die
Paketverwaltung (`pacman -S perl-image-exiftool`,
`apt install libimage-exiftool-perl`).

## Windows: Installer bauen

Auf einem Windows-Rechner (oder in CI, siehe unten):

```powershell
pwsh packaging\windows\build_windows.ps1
# Optionen: -SkipExifTool   exiftool.exe nicht mitliefern
#           -Clean          build\ und dist\ vorher leeren
```

Ergebnis: `dist\TwinTag-<version>-Setup.exe`.

Der Installer:

- installiert nach `%ProgramFiles%\TwinTag` (bzw. pro Benutzer ohne
  Admin-Rechte),
- legt Startmenue- und optional Desktop-Verknuepfung an,
- bettet `exiftool.exe` mit ein und fuegt den Installationsordner auf
  Wunsch (Haken im Assistenten) dem Benutzer-`PATH` hinzu, damit TwinTag
  exiftool findet. Beim Deinstallieren wird der PATH-Eintrag wieder
  entfernt.

## CI (GitHub Actions)

`.github/workflows/build.yml` baut beide Pakete:

- bei jedem Tag `v*` (z.B. `git tag v0.1.0 && git push --tags`) -
  Artefakte werden zusaetzlich an das GitHub-Release gehaengt,
- manuell ueber *Run workflow* (`workflow_dispatch`) - Artefakte nur als
  Build-Artifact.

Der Windows-Installer laesst sich so **ohne eigenen Windows-Rechner**
erzeugen.

## Version

Die Versionsnummer stammt aus `twintag/__init__.py` (`__version__`). Fuer
ein Release dort erhoehen, committen, taggen.

## Bekannte Stolpersteine

- **Qt/xcb unter Linux:** Startet das AppImage mit
  `could not load the Qt platform plugin "xcb"`, fehlen System-
  Bibliotheken (`libxcb-cursor0` u.a.). Die vollstaendige Liste steht im
  CI-Workflow; PyInstaller buendelt die Qt-Bibliotheken selbst, aber
  nicht diese Systemabhaengigkeiten.
- **`twintag.spec` schliesst viele Qt-Module aus** (WebEngine, Quick,
  3D, Multimedia, Charts ...), die TwinTag nicht nutzt. Wird der Code
  spaeter um eines davon erweitert, den Eintrag aus `EXCLUDES` entfernen.
- **Toter Code:** `twintag/gui/main_window.py` und `twintag/cli/` werden
  vom Einstiegspunkt nicht importiert und landen daher nicht im Bundle.
- **exiftool-Version** ist in beiden Build-Skripten gepinnt
  (`EXIFTOOL_VERSION` / `$ExifToolVersion`) - bei Bedarf dort anheben.
