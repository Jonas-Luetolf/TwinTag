#!/usr/bin/env bash
#
# Baut TwinTag als macOS-App-Bundle (TwinTag.app) und verpackt es in ein DMG.
#
#   packaging/macos/build_dmg.sh [--clean]
#
# exiftool wird auf macOS IMMER mit eingebettet (keine Opt-out-Option wie
# bei Linux/Windows): eine per Finder gestartete .app erbt den PATH der
# Login-Shell nicht, ein extern via Homebrew installiertes exiftool
# (/opt/homebrew/bin bzw. /usr/local/bin) ist darin also unsichtbar.
#
# Voraussetzungen auf dem Build-Rechner (macOS):
#   - Python 3.12+ mit pip
#   - Xcode Command Line Tools (liefert hdiutil, sips, iconutil)
#   - Internetzugang (laedt exiftool)
#
# Das fertige DMG landet unter  dist/TwinTag-<version>-<arch>.dmg
# (<arch> = arm64 auf Apple Silicon, x86_64 auf Intel - gebaut wird
# immer fuer die Architektur des Build-Rechners).
#
set -euo pipefail

# --------------------------------------------------------------------------
# Pfade / Parameter
# --------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD="${ROOT}/build/macos"
DIST="${ROOT}/dist"
APP="${DIST}/TwinTag.app"

CLEAN=0
for arg in "$@"; do
    case "${arg}" in
        --clean) CLEAN=1 ;;
        -h|--help)
            sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) echo "Unbekannte Option: ${arg}" >&2; exit 2 ;;
    esac
done

if [ "$(uname -s)" != "Darwin" ]; then
    echo "FEHLER: Dieses Skript laeuft nur auf macOS." >&2
    exit 1
fi

EXIFTOOL_VERSION="13.72"
EXIFTOOL_URL="https://sourceforge.net/projects/exiftool/files/Image-ExifTool-${EXIFTOOL_VERSION}.tar.gz/download"

ARCH="$(uname -m)"   # arm64 oder x86_64

VERSION="$(sed -nE 's/^__version__ *= *"([^"]+)".*/\1/p' "${ROOT}/twintag/__init__.py")"
: "${VERSION:?__version__ nicht in twintag/__init__.py gefunden}"

PYTHON="${PYTHON:-python3}"

echo ">> TwinTag ${VERSION} - macOS-DMG-Build (${ARCH})"
echo ">> Projekt : ${ROOT}"
echo ">> exiftool mitliefern: ja (auf macOS immer)"

# --------------------------------------------------------------------------
# Aufraeumen
# --------------------------------------------------------------------------
if [ "${CLEAN}" = 1 ]; then
    rm -rf "${ROOT}/build" "${DIST}"
fi
rm -rf "${BUILD}" "${ROOT}/build/TwinTag" "${APP}" "${DIST}/TwinTag"
mkdir -p "${BUILD}" "${DIST}"

# --------------------------------------------------------------------------
# 1. Abhaengigkeiten + PyInstaller
# --------------------------------------------------------------------------
echo ">> Installiere Laufzeit- und Build-Abhaengigkeiten"
"${PYTHON}" -m pip install --upgrade pip
"${PYTHON}" -m pip install -e "${ROOT}"
"${PYTHON}" -m pip install -r "${ROOT}/packaging/requirements-build.txt"

# --------------------------------------------------------------------------
# 2. Icon: aus dem PNG ein .icns erzeugen, falls noch keines eingecheckt ist
# --------------------------------------------------------------------------
ICNS="${ROOT}/packaging/icons/twintag.icns"
if [ ! -f "${ICNS}" ]; then
    echo ">> twintag.icns aus PNG erzeugen (sips + iconutil)"
    ICONSET="${BUILD}/twintag.iconset"
    SRC_PNG="${ROOT}/packaging/icons/twintag-512.png"
    rm -rf "${ICONSET}"
    mkdir -p "${ICONSET}"
    for size in 16 32 128 256 512; do
        sips -z "${size}" "${size}" "${SRC_PNG}" \
            --out "${ICONSET}/icon_${size}x${size}.png" >/dev/null
        double=$((size * 2))
        sips -z "${double}" "${double}" "${SRC_PNG}" \
            --out "${ICONSET}/icon_${size}x${size}@2x.png" >/dev/null
    done
    iconutil -c icns "${ICONSET}" -o "${ICNS}"
fi

# --------------------------------------------------------------------------
# 3. PyInstaller-Bundle (erzeugt dist/TwinTag.app)
# --------------------------------------------------------------------------
echo ">> PyInstaller-Bundle erzeugen"
cd "${ROOT}"
"${PYTHON}" -m PyInstaller packaging/twintag.spec --noconfirm \
    --distpath "${DIST}" \
    --workpath "${ROOT}/build/pyinstaller"

test -d "${APP}" || {
    echo "FEHLER: ${APP} wurde nicht erzeugt" >&2
    exit 1
}
test -x "${APP}/Contents/MacOS/TwinTag" || {
    echo "FEHLER: ${APP}/Contents/MacOS/TwinTag fehlt" >&2
    exit 1
}

# --------------------------------------------------------------------------
# 4. exiftool (Perl-Standalone) ins App-Bundle legen (immer)
# --------------------------------------------------------------------------
echo ">> exiftool ${EXIFTOOL_VERSION} herunterladen und einbetten"
ET_TGZ="${BUILD}/Image-ExifTool-${EXIFTOOL_VERSION}.tar.gz"
curl -fL "${EXIFTOOL_URL}" -o "${ET_TGZ}"
tar -xzf "${ET_TGZ}" -C "${BUILD}"
ET_SRC="${BUILD}/Image-ExifTool-${EXIFTOOL_VERSION}"
MACOS_DIR="${APP}/Contents/MacOS"
cp -a "${ET_SRC}/exiftool" "${MACOS_DIR}/exiftool"
cp -a "${ET_SRC}/lib"      "${MACOS_DIR}/lib"
chmod +x "${MACOS_DIR}/exiftool"
# rthook_path.py legt Contents/MacOS beim Start vor den PATH, damit
# shutil.which("exiftool") das hier findet.
echo "   (benoetigt ein System-perl auf dem Zielrechner - bei macOS vorhanden)"

# --------------------------------------------------------------------------
# 5. Ad-hoc-Signatur (kein Developer-Zertifikat) - verhindert unter
#    Apple Silicon "beschaedigt"-Meldungen fuer das frisch gebaute Bundle
# --------------------------------------------------------------------------
if command -v codesign >/dev/null 2>&1; then
    echo ">> Ad-hoc-Signatur setzen"
    codesign --force --deep --sign - "${APP}" || \
        echo "   (codesign fehlgeschlagen - DMG wird trotzdem gebaut)"
fi

# --------------------------------------------------------------------------
# 6. DMG bauen (hdiutil, macOS-Bordmittel)
# --------------------------------------------------------------------------
STAGING="${BUILD}/dmg"
rm -rf "${STAGING}"
mkdir -p "${STAGING}"
cp -a "${APP}" "${STAGING}/TwinTag.app"
ln -s /Applications "${STAGING}/Applications"

OUT="${DIST}/TwinTag-${VERSION}-${ARCH}.dmg"
rm -f "${OUT}"
echo ">> DMG bauen -> ${OUT}"
hdiutil create \
    -volname "TwinTag ${VERSION}" \
    -srcfolder "${STAGING}" \
    -fs HFS+ \
    -format UDZO \
    -ov \
    "${OUT}"

echo
echo ">> Fertig: ${OUT}"
ls -lh "${OUT}"
