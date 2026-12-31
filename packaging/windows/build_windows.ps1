<#
.SYNOPSIS
    Baut TwinTag als Windows-Installer (TwinTag-<version>-Setup.exe).

.DESCRIPTION
    1. installiert Laufzeit- und Build-Abhaengigkeiten
    2. laedt optional exiftool.exe herunter und legt es ins Bundle
    3. erzeugt mit PyInstaller ein onedir-Bundle (dist\TwinTag)
    4. kompiliert daraus mit Inno Setup (ISCC.exe) den Installer

    Voraussetzungen:
      - Python 3.12+ im PATH
      - Inno Setup 6 (ISCC.exe) im PATH oder unter dem Standardpfad
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
        (Installation z.B. via  winget install JRSoftware.InnoSetup)

.PARAMETER SkipExifTool
    exiftool.exe NICHT mitliefern.

.PARAMETER Clean
    build\ und dist\ vorher loeschen.

.EXAMPLE
    pwsh packaging\windows\build_windows.ps1
#>
[CmdletBinding()]
param(
    [switch]$SkipExifTool,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root      = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
$Dist      = Join-Path $Root "dist"
$BundleDir = Join-Path $Dist "TwinTag"

$ExifToolVersion = "13.72"
$ExifToolUrl = "https://sourceforge.net/projects/exiftool/files/exiftool-${ExifToolVersion}_64.zip/download"
$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

# --- Version aus twintag/__init__.py -------------------------------------
$initPy  = Get-Content (Join-Path $Root "twintag\__init__.py") -Raw
if ($initPy -notmatch '__version__\s*=\s*"([^"]+)"') { throw "__version__ nicht in twintag\__init__.py gefunden" }
$Version = $Matches[1]

Write-Host ">> TwinTag $Version - Windows-Installer-Build"
Write-Host ">> Projekt : $Root"
Write-Host ">> exiftool mitliefern: $([bool](-not $SkipExifTool))"

# --- Aufraeumen --------------------------------------------------------
if ($Clean) {
    Remove-Item -Recurse -Force (Join-Path $Root "build"), $Dist -ErrorAction SilentlyContinue
}
Remove-Item -Recurse -Force $BundleDir -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $Dist | Out-Null

# --- 1. Abhaengigkeiten ---------------------------------------------------
Write-Host ">> Installiere Laufzeit- und Build-Abhaengigkeiten"
& $Python -m pip install --upgrade pip
& $Python -m pip install -e $Root
& $Python -m pip install -r (Join-Path $Root "packaging\requirements-build.txt")

# --- 2. PyInstaller-Bundle ---------------------------------------------
Write-Host ">> PyInstaller-Bundle erzeugen"
Push-Location $Root
try {
    & $Python -m PyInstaller "packaging\twintag.spec" --noconfirm `
        --distpath $Dist `
        --workpath (Join-Path $Root "build\pyinstaller")
}
finally {
    Pop-Location
}

$exe = Join-Path $BundleDir "TwinTag.exe"
if (-not (Test-Path $exe)) {
    throw "dist\TwinTag\TwinTag.exe wurde nicht erzeugt"
}

# --- 3. optional: exiftool.exe mitliefern ------------------------------
if (-not $SkipExifTool) {
    Write-Host ">> exiftool $ExifToolVersion herunterladen"

    $zip = Join-Path $env:TEMP "exiftool-$ExifToolVersion.zip"
    $ext = Join-Path $env:TEMP "exiftool-$ExifToolVersion"

    # Download
    Write-Host "   Download: $ExifToolUrl"
    curl.exe -L --fail --silent --show-error `
        "$ExifToolUrl" `
        -o "$zip"

    if ($LASTEXITCODE -ne 0) {
        throw "ExifTool-Download fehlgeschlagen (curl exit code $LASTEXITCODE)"
    }

    if (-not (Test-Path $zip)) {
        throw "ExifTool-ZIP wurde nicht erzeugt: $zip"
    }

    Write-Host "   Download erfolgreich: $zip"

    # ZIP entpacken
    Write-Host "   Entpacke ZIP nach: $ext"

    Remove-Item -Recurse -Force $ext -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $ext | Out-Null

    Expand-Archive -Path $zip -DestinationPath $ext -Force

    Write-Host "   ZIP erfolgreich entpackt"

    # Exe suchen
    Write-Host "   Suche exiftool.exe"

    $src = Get-ChildItem `
        -Path $ext `
        -Recurse `
        -Filter "exiftool*.exe" |
        Select-Object -First 1

    if (-not $src) {
        throw "Keine exiftool*.exe im ZIP gefunden"
    }

    Write-Host "   Gefunden: $($src.FullName)"

    Copy-Item `
        $src.FullName `
        (Join-Path $BundleDir "exiftool.exe") `
        -Force

    # exiftool_files kopieren
    $files = Join-Path $src.DirectoryName "exiftool_files"

    if (Test-Path $files) {
        Write-Host "   Kopiere exiftool_files"
        Copy-Item `
            $files `
            (Join-Path $BundleDir "exiftool_files") `
            -Recurse `
            -Force
    }

    Write-Host "   exiftool.exe ins Bundle kopiert"
}

# --- 4. Inno Setup ----------------------------------------------------
$iscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue

if ($iscc) {
    $iscc = $iscc.Source
} else {
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )

    $iscc = $candidates |
        Where-Object { Test-Path $_ } |
        Select-Object -First 1

    if (-not $iscc) {
        throw "ISCC.exe (Inno Setup 6) nicht gefunden."
    }
}

Write-Host ">> Installer kompilieren mit $iscc"
& $iscc (Join-Path $ScriptDir "twintag.iss") `
    "/DMyAppVersion=$Version" `
    "/DSourceDir=$BundleDir"

$out = Join-Path $Dist "TwinTag-$Version-Setup.exe"
Write-Host ""
Write-Host ">> Fertig: $out"
Get-Item $out | Format-List Name, Length, LastWriteTime
