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

$ExifToolVersion = "13.59"
$ExifToolUrl     = "https://sourceforge.net/projects/exiftool/files/Image-ExifTool-${ExifToolVersion}.tar.gz/download"

$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }

# --- Version aus twintag/__init__.py -------------------------------------
$initPy  = Get-Content (Join-Path $Root "twintag\__init__.py") -Raw
$Version = if ($initPy -match '__version__\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"') { $Matches[1] } else { "0.0.0" }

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

    curl.exe -L --fail --silent --show-error `
        "$ExifToolUrl" `
        -o "$zip"

    if (-not (Test-Path $zip)) {
        throw "ExifTool-Download fehlgeschlagen: $zip wurde nicht erzeugt"
    }

    Write-Host "   Download erfolgreich: $zip"

    Remove-Item -Recurse -Force $ext -ErrorAction SilentlyContinue
    Expand-Archive -Path $zip -DestinationPath $ext -Force

    $src = Get-ChildItem -Path $ext -Recurse -Filter "exiftool*.exe" |
        Select-Object -First 1

    if (-not $src) {
        throw "exiftool.exe wurde im heruntergeladenen Archiv nicht gefunden"
    }

    Copy-Item $src.FullName (Join-Path $BundleDir "exiftool.exe") -Force

    $files = Join-Path $src.DirectoryName "exiftool_files"

    if (Test-Path $files) {
        Copy-Item $files `
            (Join-Path $BundleDir "exiftool_files") `
            -Recurse -Force
    }

    Write-Host "   exiftool.exe ins Bundle kopiert"
}

# --- 4. Inno Setup ----------------------------------------------------
$iscc = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if (-not $iscc) {
    $candidate = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if (Test-Path $candidate) { $iscc = $candidate } else {
        throw "ISCC.exe (Inno Setup 6) nicht gefunden. Installation: winget install JRSoftware.InnoSetup"
    }
} else {
    $iscc = $iscc.Source
}

Write-Host ">> Installer kompilieren mit $iscc"
& $iscc (Join-Path $ScriptDir "twintag.iss") `
    "/DMyAppVersion=$Version" `
    "/DSourceDir=$BundleDir"

$out = Join-Path $Dist "TwinTag-$Version-Setup.exe"
Write-Host ""
Write-Host ">> Fertig: $out"
Get-Item $out | Format-List Name, Length, LastWriteTime
