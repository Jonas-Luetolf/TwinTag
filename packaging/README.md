# Packaging / Build

Dieser Ordner enthaelt alles, um TwinTag als **fertig installierbare
GUI-Anwendung** auszuliefern - ohne dass Endnutzer Python, pip oder eine
virtuelle Umgebung anfassen muessen.

| Ziel | Format | Skript | Status |
|------|--------|--------|--------|
| Linux (x86_64) | AppImage (portabel, keine Installation) | `linux/build_appimage.sh` | umgesetzt |
| Windows (x64) | Setup-`.exe` (Inno Setup) | `windows/build_windows.ps1` | umgesetzt |
| macOS (arm64 / x86_64) | `.app` in einem `.dmg` | `macos/build_dmg.sh` | umgesetzt |

Gemeinsame Basis ist **PyInstaller** (`twintag.spec`): daraus entsteht je
Plattform ein onedir-Bundle in `dist/`, das anschliessend zu AppImage bzw.
Installer verpackt wird.

```
packaging/
├── twintag.spec              # gemeinsame PyInstaller-Spezifikation
├── rthook_path.py            # Runtime-Hook: Bundle-Ordner vor den PATH
├── requirements-build.txt    # nur zum Bauen (pyinstaller)
├── icons/                    # twintag.svg + daraus generierte .png/.ico/.icns
├── linux/
│   ├── build_appimage.sh
│   ├── AppRun
│   └── twintag.desktop
├── windows/
│   ├── build_windows.ps1
│   └── twintag.iss
└── macos/
    └── build_dmg.sh
```

Der Runtime-Hook `rthook_path.py` legt beim Start der gefrorenen App das
Verzeichnis der ausfuehrbaren Datei vor den `PATH`. Dadurch findet
`shutil.which("exiftool")` ein exiftool, das die Build-Skripte direkt
neben die Binary bzw. in `TwinTag.app/Contents/MacOS` gelegt haben - auf
macOS der einzige Weg (kein Installer, der den PATH anpasst).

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
- macOS: **Xcode Command Line Tools** (`xcode-select --install`) fuer
  `hdiutil`, `sips`, `iconutil`, `codesign`. Gebaut wird immer fuer die
  Architektur des Build-Rechners (Apple Silicon -> `arm64`, Intel ->
  `x86_64`); ein universelles Bundle entsteht nicht.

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

## macOS: DMG bauen

Auf einem Mac (oder in CI, siehe unten):

```bash
packaging/macos/build_dmg.sh          # Standard-Build
packaging/macos/build_dmg.sh --clean  # build/ und dist/ vorher leeren
```

Ergebnis: `dist/TwinTag-<version>-<arch>.dmg` (`<arch>` = `arm64` bzw.
`x86_64`). Das DMG enthaelt `TwinTag.app` und eine Verknuepfung nach
`/Applications` - der Nutzer zieht die App per Drag & Drop dorthin.

Anders als bei Linux/Windows gibt es **keine `--with-exiftool`-Option** -
exiftool wird auf macOS immer eingebettet. Grund: eine per Finder (bzw.
`open`) gestartete `.app` erbt den PATH der Login-Shell nicht, sondern
laeuft mit dem minimalen launchd-PATH (`/usr/bin:/bin:/usr/sbin:/sbin`).
Ein extern via Homebrew installiertes exiftool liegt unter
`/opt/homebrew/bin` (Apple Silicon) bzw. `/usr/local/bin` (Intel) und ist
fuer `shutil.which("exiftool")` im Bundle damit unsichtbar - egal ob es
im Terminal funktioniert. Nur das eingebettete exiftool, das
`rthook_path.py` ueber `Contents/MacOS` in den PATH hebt, wird zuverlaessig
gefunden.

Ablauf des Skripts:

1. Laufzeit- und Build-Abhaengigkeiten installieren.
2. `packaging/icons/twintag.icns` aus dem PNG erzeugen, falls noch keines
   eingecheckt ist (`sips` + `iconutil`).
3. PyInstaller baut aus `twintag.spec` ein `.app`-Bundle (der
   `BUNDLE`-Block in der Spec greift nur auf macOS).
4. Das Perl-Standalone-`exiftool` samt `lib/` wird nach
   `TwinTag.app/Contents/MacOS` gelegt. Das braucht ein **System-`perl`**
   auf dem Zielrechner (bei macOS vorhanden).
5. Ad-hoc-Signatur (`codesign --sign -`) - kein Developer-Zertifikat,
   verhindert aber die "ist beschaedigt"-Meldung fuer das frisch gebaute
   Bundle auf Apple Silicon.
6. `hdiutil` verpackt alles in ein komprimiertes DMG.

Das DMG ist **nicht notariell beglaubigt** (keine Apple-Developer-ID).
Beim ersten Start muss der Nutzer die App per Rechtsklick -> *Oeffnen*
bzw. ueber *Systemeinstellungen -> Datenschutz & Sicherheit* freigeben.

## CI (GitHub Actions)

`.github/workflows/build.yml` baut alle drei Pakete:

- bei jedem Tag `v*` (z.B. `git tag v0.1.0 && git push --tags`) -
  Artefakte werden zusaetzlich an das GitHub-Release gehaengt,
- manuell ueber *Run workflow* (`workflow_dispatch`) - Artefakte nur als
  Build-Artifact.

Der Windows-Installer und das macOS-DMG lassen sich so **ohne eigenen
Windows- bzw. Mac-Rechner** erzeugen. Der `macos-dmg`-Job laeuft auf
`macos-14` (Apple Silicon) und liefert daher ein `arm64`-DMG; fuer einen
Intel-Build den Runner auf `macos-13` umstellen.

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
- **exiftool-Version** ist in allen drei Build-Skripten gepinnt
  (`EXIFTOOL_VERSION` / `$ExifToolVersion`) - bei Bedarf dort anheben.
  Linux und macOS teilen sich denselben Perl-Standalone-Tarball von
  SourceForge.
- **macOS ohne Signatur:** Gatekeeper markiert das nicht beglaubigte DMG
  als nicht vertrauenswuerdig. Erststart per Rechtsklick -> *Oeffnen*.
  Fuer eine echte Auslieferung waeren eine Apple-Developer-ID,
  `codesign` mit Zertifikat und `notarytool` noetig.
- **macOS-Perl:** Das gebuendelte exiftool ist die Perl-Version und
  braucht `/usr/bin/perl`. Apple kuendigt an, Skriptsprachen-Laufzeiten
  irgendwann zu entfernen - dann muss auf eine andere exiftool-Variante
  (z.B. Homebrew-Abhaengigkeit) umgestellt werden.
