#!/usr/bin/env bash
# Build the Arena 7 Lighting AppImage into ./dist (run from anywhere).
#
#   appimage/build-appimage.sh
#
# Needs network on the first run (downloads are then cached under
# appimage/cache/). Every download (python-appimage base image, appimagetool,
# the PySide6 wheels) is checked against appimage/pins.sh and the *.lock files
# by fetch-pinned.sh; the AppImage's pip then installs only from those verified
# wheels (PIP_NO_INDEX=1). The app bundles gui.py + the daemon modules with
# PySide6-Essentials only — no numpy, no Noctalia.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$here")"
dist="$root/dist"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# No __version__ in the project; bump here for each release.
version="0.1.0"
arch="$(uname -m)"

"$here/fetch-pinned.sh" "$work" "$arch"

# Stage a clean copy: recipe metadata and the app modules (stdlib + PySide6
# only; numpy is an optional runtime extra and must NOT be bundled). gui.py
# imports ambient/arena_rgb/sampler from its own directory, so all four go
# into one bundle folder; $APPIMAGE puts gui.py into child-process mode.
mkdir -p "$work/recipe" "$work/extra"
cp "$here"/recipe/* "$work/recipe/"
cp "$here/requirements.txt" "$work/recipe/requirements.txt"
app="$root/arena-7-lighting"
mkdir -p "$work/extra/arena_lighting"
cp "$app"/{gui.py,ambient.py,arena_rgb.py,sampler.py} "$work/extra/arena_lighting/"
find "$work/extra" -name __pycache__ -type d -prune -exec rm -rf {} +

# --no-packaging leaves an AppDir; appimagetool is run here because
# python-appimage mishandles output names derived from a desktop entry name
# containing spaces. PIP_NO_INDEX: the base image's pip installs the
# requirements from the verified wheels only, never PyPI.
(
    cd "$work"
    PIP_NO_INDEX=1 PIP_FIND_LINKS="$work/wheels" PIP_DISABLE_PIP_VERSION_CHECK=1 \
        "$work/venv/bin/python-appimage" build app --no-packaging \
        -b "$(echo "$work"/base/python*.AppImage)" -n arena-7-lighting \
        "$work/recipe" \
        -x "$work/extra/arena_lighting"
)

appdir="$(find "$work" -maxdepth 1 -mindepth 1 -type d -name '*-'"$arch" | head -n 1)"
[ -n "$appdir" ] || { echo "AppDir was not produced" >&2; exit 1; }
if [ -f "$root/LICENSE" ]; then
    license_dir="$appdir/usr/share/licenses/Arena-7-Lighting"
    mkdir -p "$license_dir"
    cp "$root/LICENSE" "$license_dir/LICENSE"
fi

# The app uses QtCore/Gui/Widgets with the xcb, wayland and offscreen platforms.
# Drop the other PySide6 modules, the Qml/Quick/Labs stack, Qt libraries that
# no kept module or plugin needs (checked with readelf below), tools and all
# translations. Keep-list from the wheel's NEEDED graph: Core, DBus, Gui,
# Widgets, XcbQpa, WaylandClient, WlShellIntegration, OpenGL (used by the
# wayland graphics-integration-client plugins).
pyside="$(find "$appdir" -type d -name PySide6 -path '*site-packages*' | head -n 1)"
[ -n "$pyside" ] || { echo "PySide6 not found in AppDir" >&2; exit 1; }
find "$pyside" -maxdepth 1 \( -name 'Qt*.abi3.so' -o -name 'Qt*.pyi' \) \
    ! -name 'QtCore.*' ! -name 'QtGui.*' ! -name 'QtWidgets.*' ! -name 'QtDBus.*' -delete
find "$pyside" -maxdepth 1 -type f -name 'PySide6_*.json' -delete
keep='libQt6Core\.so\.6|libQt6DBus\.so\.6|libQt6Gui\.so\.6|libQt6Widgets\.so\.6|libQt6XcbQpa\.so\.6|libQt6WaylandClient\.so\.6|libQt6WlShellIntegration\.so\.6|libQt6OpenGL\.so\.6'
while read -r lib; do
    basename "$lib" | grep -Eq "^($keep)$" || rm -f "$lib"
done < <(find "$pyside/Qt/lib" -maxdepth 1 -name 'libQt6*.so*' -o -name 'libav*' -o -name 'libsw*')
plugins="$pyside/Qt/plugins"
# Platforms: desktop (xcb), wayland and the offscreen one (--selftest uses it).
find "$plugins/platforms" -maxdepth 1 -name '*.so' \
    ! -name 'libqxcb.so' ! -name 'libqwayland.so' ! -name 'libqoffscreen.so' -delete
rm -f "$plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so" \
      "$plugins/imageformats/libqsvg.so" "$plugins/imageformats/libqpdf.so" \
      "$plugins/wayland-decoration-client/libadwaita.so"
rm -rf "$plugins"/{iconengines,vectorimageformats,networkinformation,tls,sqldrivers,printsupport,generic,qmltooling,designer,egldeviceintegrations,wayland-graphics-integration-server}
rm -rf "$pyside"/Qt/{qml,metatypes,translations,typesystems,scripts,glue,doc,libexec} \
       "$pyside"/include "$pyside"/svgtoqml "$pyside"/pyside6-*
# The QML binding module is only loaded by the pruned QML modules; it would
# keep libQt6Qml/libQt6Network alive. libpyside6.abi3.so itself stays (the
# kept QtWidgets/QtGui modules load it).
rm -f "$pyside"/libpyside6qml*
for tool in assistant balsam balsamui designer linguist lrelease lupdate \
    qmlformat qmllint qmlls qsb uic rcc deploy; do rm -rf "$pyside/$tool"; done

# python-appimage ships pip/build tooling, Tk and the stdlib test suite; the
# app needs none of them.
stdlib="$(find "$appdir/opt" -maxdepth 3 -type d -name 'python3.*' -path '*/lib/*' | head -n 1)"
[ -n "$stdlib" ] || { echo "Python stdlib not found in AppDir" >&2; exit 1; }
find "$stdlib" -maxdepth 1 \( -name test -o -name tkinter -o -name idlelib -o -name turtledemo \
    -o -name lib2to3 -o -name ensurepip -o -name 'config-*' \) -exec rm -rf {} +
rm -f "$stdlib"/lib-dynload/_tkinter.* "$stdlib"/lib-dynload/_ctypes_test.* \
    "$appdir"/usr/lib/libtcl8*.so* "$appdir"/usr/lib/libtk8*.so*
for name in pip build pyproject_hooks certifi; do
    rm -rf "${stdlib:?}/site-packages/$name" "${stdlib:?}/site-packages/$name"-*.dist-info
done

# Fail the build rather than ship a Qt library or plugin whose dependency was
# pruned above.
command -v readelf >/dev/null || { echo "readelf (binutils) is required" >&2; exit 1; }
missing="$(find "$pyside" -type f \( -name '*.so' -o -name '*.so.*' \) -print0 \
    | xargs -0 readelf -d 2>/dev/null \
    | sed -n 's/.*NEEDED.*\[\(libQt6[A-Za-z0-9]*\.so[.0-9]*\)\].*/\1/p' | sort -u \
    | while read -r lib; do [ -e "$pyside/Qt/lib/$lib" ] || echo "$lib"; done)"
[ -z "$missing" ] || { echo "Pruned Qt libraries are still required:" >&2; echo "$missing" >&2; exit 1; }

chmod -R a+rX "$appdir"
# The verified appimagetool, extracted so packaging needs no FUSE.
(cd "$work" && ./appimagetool.AppImage --appimage-extract >/dev/null && mv squashfs-root appimagetool)
appimagetool="$work/appimagetool/AppRun"

mkdir -p "$dist"
output="$dist/Arena-7-Lighting-$version-$arch.AppImage"
# zstd 22 costs no start time; block size does (FUSE decompresses whole blocks
# on every launch). 256K blocks measured best on Umbriel's build.
ARCH="$arch" "$appimagetool" --no-appstream --comp zstd \
    --mksquashfs-opt -Xcompression-level --mksquashfs-opt 22 \
    --mksquashfs-opt -b --mksquashfs-opt 256K "$appdir" "$output"
chmod +x "$output"
echo "Built $output"
