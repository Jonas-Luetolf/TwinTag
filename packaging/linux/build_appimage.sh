#!/usr/bin/env bash
#
# Baut TwinTag als portables AppImage (x86_64).
#
#   packaging/linux/build_appimage.sh [--with-exiftool] [--clean]
#
# Voraussetzungen auf dem Build-Rechner:
#   - Python 3.12+ mit pip
#   - Standard-Bauwerkzeuge (tar, wget/curl)
#   - Internetzugang (laedt appimagetool und optional exiftool)
#
# Das fertige AppImage landet unter  dist/TwinTag-<version>-x86_64.AppImage
#
set -euo pipefail

# --------------------------------------------------------------------------
# Pfade / Parameter
# --------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BUILD="${ROOT}/build/appimage"
DIST="${ROOT}/dist"
APPDIR="${BUILD}/TwinTag.AppDir"

WITH_EXIFTOOL=0
CLEAN=0
for arg in "$@"; do
    case "${arg}" in
        --with-exiftool) WITH_EXIFTOOL=1 ;;
        --clean)         CLEAN=1 ;;
        -h|--help)
            sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) echo "Unbekannte Option: ${arg}" >&2; exit 2 ;;
    esac
done

EXIFTOOL_VERSION="13.59"
EXIFTOOL_URL="https://sourceforge.net/projects/exiftool/files/Image-ExifTool-${EXIFTOOL_VERSION}.tar.gz/download"
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"

VERSION="$(sed -nE 's/^__version__ *= *"([^"]+)".*/\1/p' "${ROOT}/twintag/__init__.py")"
: "${VERSION:?__version__ nicht in twintag/__init__.py gefunden}"

PYTHON="${PYTHON:-python3}"

echo ">> TwinTag ${VERSION} - AppImage-Build"
echo ">> Projekt : ${ROOT}"
echo ">> exiftool mitliefern: $([ "${WITH_EXIFTOOL}" = 1 ] && echo ja || echo nein)"

# --------------------------------------------------------------------------
# Aufraeumen
# --------------------------------------------------------------------------
if [ "${CLEAN}" = 1 ]; then
    rm -rf "${ROOT}/build" "${DIST}"
fi
rm -rf "${BUILD}" "${ROOT}/build/twintag"
mkdir -p "${BUILD}" "${DIST}"

# --------------------------------------------------------------------------
# 1. Abhaengigkeiten + PyInstaller
# --------------------------------------------------------------------------
echo ">> Installiere Laufzeit- und Build-Abhaengigkeiten"
"${PYTHON}" -m pip install --upgrade pip
"${PYTHON}" -m pip install -e "${ROOT}"
"${PYTHON}" -m pip install -r "${ROOT}/packaging/requirements-build.txt"

# --------------------------------------------------------------------------
# 2. PyInstaller-Bundle
# --------------------------------------------------------------------------
echo ">> PyInstaller-Bundle erzeugen"
cd "${ROOT}"
"${PYTHON}" -m PyInstaller packaging/twintag.spec --noconfirm \
    --distpath "${ROOT}/dist" \
    --workpath "${ROOT}/build/pyinstaller"

test -x "${ROOT}/dist/twintag/twintag" || {
    echo "FEHLER: dist/twintag/twintag wurde nicht erzeugt" >&2
    exit 1
}

# --------------------------------------------------------------------------
# 3. AppDir zusammenstellen
# --------------------------------------------------------------------------
echo ">> AppDir aufbauen"
mkdir -p "${APPDIR}/usr/bin" \
         "${APPDIR}/usr/share/icons/hicolor/256x256/apps" \
         "${APPDIR}/usr/share/applications" \
         "${APPDIR}/usr/share/metainfo"

cp -a "${ROOT}/dist/twintag/." "${APPDIR}/usr/bin/"

install -m 0755 "${SCRIPT_DIR}/AppRun"           "${APPDIR}/AppRun"
install -m 0644 "${SCRIPT_DIR}/twintag.desktop"  "${APPDIR}/twintag.desktop"
install -m 0644 "${SCRIPT_DIR}/twintag.desktop"  "${APPDIR}/usr/share/applications/twintag.desktop"
install -m 0644 "${ROOT}/packaging/icons/twintag.png" "${APPDIR}/twintag.png"
install -m 0644 "${ROOT}/packaging/icons/twintag.png" \
        "${APPDIR}/usr/share/icons/hicolor/256x256/apps/twintag.png"
ln -sf twintag.png "${APPDIR}/.DirIcon"

if [ -f "${SCRIPT_DIR}/twintag.appdata.xml" ]; then
    install -m 0644 "${SCRIPT_DIR}/twintag.appdata.xml" \
        "${APPDIR}/usr/share/metainfo/twintag.appdata.xml"
fi

# --------------------------------------------------------------------------
# 4. optional: exiftool (Perl-Standalone) mitliefern
# --------------------------------------------------------------------------
if [ "${WITH_EXIFTOOL}" = 1 ]; then
    echo ">> exiftool ${EXIFTOOL_VERSION} herunterladen und einbetten"
    ET_TGZ="${BUILD}/Image-ExifTool-${EXIFTOOL_VERSION}.tar.gz"
    curl -fL "${EXIFTOOL_URL}" -o "${ET_TGZ}"
    tar -xzf "${ET_TGZ}" -C "${BUILD}"
    ET_SRC="${BUILD}/Image-ExifTool-${EXIFTOOL_VERSION}"
    cp -a "${ET_SRC}/exiftool" "${APPDIR}/usr/bin/exiftool"
    cp -a "${ET_SRC}/lib"      "${APPDIR}/usr/bin/lib"
    chmod +x "${APPDIR}/usr/bin/exiftool"
    echo "   (benoetigt ein System-perl auf dem Zielrechner)"
fi

# --------------------------------------------------------------------------
# 5. appimagetool holen und AppImage bauen
# --------------------------------------------------------------------------
TOOL="${BUILD}/appimagetool-x86_64.AppImage"
if [ ! -x "${TOOL}" ]; then
    echo ">> appimagetool herunterladen"
    curl -fL "${APPIMAGETOOL_URL}" -o "${TOOL}"
    chmod +x "${TOOL}"
fi

OUT="${DIST}/TwinTag-${VERSION}-x86_64.AppImage"
echo ">> AppImage bauen -> ${OUT}"
export ARCH=x86_64
export APPIMAGE_EXTRACT_AND_RUN=1   # laeuft auch ohne FUSE (z.B. in CI)
"${TOOL}" --no-appstream "${APPDIR}" "${OUT}"

echo
echo ">> Fertig: ${OUT}"
ls -lh "${OUT}"
