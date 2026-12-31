#!/usr/bin/env bash
# Build the Arena 7 Lighting AppImage into ./dist (run from anywhere).
#
#   appimage/build-appimage.sh
#
# Needs network access. Every download (python-appimage, the Python base image,
# appimagetool and the wheels from requirements.txt with their dependencies) is
# checked against appimage/pins.sh and the *.lock files first (fetch-pinned.sh;
# downloads are cached under appimage/cache/); the AppImage's pip then installs
# only from those verified wheels. Structure mirrors Umbriel-Settings' appimage/.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$here")"
dist="$root/dist"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# No __version__ in the project; bump here for each release.
version="0.4.4"
arch="$(uname -m)"

"$here/fetch-pinned.sh" "$work" "$arch"

# Stage a clean copy: recipe metadata, pinned requirements, and the app + the
# shared UI it runs. Layout inside the AppImage:
#   arena-7-lighting/{main.py,app_window.py,instance.py,host/,ambient.py,arena_rgb.py,sampler.py,sessionwatch.py,wlcapture.py}
#     (host/paths.py: PACKAGE_DIR = the dir holding host/)
#   arena-7-lighting/ui_shared/{panel.luau,lib/,arena_helper.py}  (paths.BUNDLED_UI)
#   arena-7-lighting/arena-7-lighting.png  (main.py's app_icon() looks beside itself)
# The AppImage runtime sets $APPIMAGE, which puts arena_helper into
# child-process mode for ambient.py; ARENA_CORE_DIR (entrypoint) is the
# load_core() fallback to ambient.py in the bundle.
mkdir -p "$work/recipe" "$work/extra"
cp "$here"/recipe/* "$work/recipe/"
cp "$here/requirements.txt" "$work/recipe/requirements.txt"
app="$root/arena-7-lighting-app"
plugin="$root/arena-7-lighting"
mkdir -p "$work/extra/arena-7-lighting/ui_shared"
cp "$app"/{main.py,app_window.py,instance.py,ambient.py,arena_rgb.py,sampler.py,sessionwatch.py,wlcapture.py} \
    "$work/extra/arena-7-lighting/"
cp -R "$app/host" "$work/extra/arena-7-lighting/host"
# The app runs the plugin's Luau UI; host/paths.py finds this bundled copy first.
cp -R "$plugin"/panel.luau "$plugin"/arena_helper.py "$plugin"/lib \
    "$work/extra/arena-7-lighting/ui_shared/"
cp "$here/recipe/arena-7-lighting.png" "$work/extra/arena-7-lighting/"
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
        -x "$work/extra/arena-7-lighting"
)

appdir="$(find "$work" -maxdepth 1 -mindepth 1 -type d -name '*-'"$arch" | head -n 1)"
[ -n "$appdir" ] || { echo "AppDir was not produced" >&2; exit 1; }
# LGPL/GPL and the permissive licenses all ask for their notices in every copy.
license_dir="$appdir/usr/share/licenses/Arena-7-Lighting"
mkdir -p "$license_dir/appimage"
cp "$root/LICENSE" "$root/THIRD_PARTY_LICENSES.md" "$license_dir/"
cp -R "$here/licenses" "$license_dir/appimage/"
# The runtime in the notice must be the one inside.
runtime="$(sed -n "s#^RUNTIME_URL_$arch=.*/download/\([^/]*\)/.*#\1#p" "$here/pins.sh")"
grep -qF "| AppImage runtime $runtime," "$license_dir/THIRD_PARTY_LICENSES.md" \
    || { echo "THIRD_PARTY_LICENSES.md does not say: AppImage runtime $runtime" >&2; exit 1; }
chmod -R a+rX "$appdir"

# The app uses QtCore/Gui/Widgets/Network plus QtWebEngine (with QtWebChannel)
# for its UI. WebEngine needs Qml/Quick/Positioning/OpenGL/PrintSupport
# libraries, QtWebEngineProcess (Qt/libexec), its resources and locales. Drop
# the other PySide6 modules and Qt libraries (3D, Multimedia/ffmpeg, Designer,
# Charts, ...), tools and the remaining translations.
pyside="$(find "$appdir" -type d -name PySide6 -path '*site-packages*' | head -n 1)"
[ -n "$pyside" ] || { echo "PySide6 not found in AppDir" >&2; exit 1; }
find "$pyside" -maxdepth 1 \( -name 'Qt*.abi3.so' -o -name 'Qt*.pyi' \) \
    ! -name 'QtCore.*' ! -name 'QtGui.*' ! -name 'QtWidgets.*' ! -name 'QtNetwork.*' \
    ! -name 'QtWebChannel.*' ! -name 'QtWebEngineCore.*' ! -name 'QtWebEngineWidgets.*' \
    ! -name 'QtPrintSupport.*' -delete
find "$pyside" -maxdepth 1 -type f -name 'PySide6_*.json' -delete
find "$pyside/Qt/lib" -maxdepth 1 \( \
    -name 'libQt63D*' -o -name 'libQt6Multimedia*' -o -name 'libQt6Designer*' -o -name 'libQt6Pdf*' \
    -o -name 'libQt6Charts*' -o -name 'libQt6Graphs*' -o -name 'libQt6DataVisualization*' \
    -o -name 'libQt6Location*' -o -name 'libQt6Sensors*' \
    -o -name 'libQt6Bluetooth*' -o -name 'libQt6Nfc*' -o -name 'libQt6ShaderTools*' \
    -o -name 'libQt6Help*' -o -name 'libQt6Test*' -o -name 'libQt6Sql*' \
    -o -name 'libav*' -o -name 'libsw*' \
    -o -name 'libQt6Quick3D*' -o -name 'libQt6SpatialAudio*' -o -name 'libQt6VirtualKeyboard*' \
    -o -name 'libQt6RemoteObjects*' -o -name 'libQt6Scxml*' -o -name 'libQt6StateMachine*' \
    -o -name 'libQt6TextToSpeech*' -o -name 'libQt6Serial*' -o -name 'libQt6HttpServer*' \
    -o -name 'libQt6WebView*' -o -name 'libQt6Lottie*' \) -delete
rm -f "$pyside"/Qt/plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so
find "$pyside/Qt/translations" -mindepth 1 -maxdepth 1 ! -name 'qtwebengine_locales' -exec rm -rf {} +
# The UI is English and has no browser chrome: one WebEngine locale is enough,
# and DevTools is unused.
find "$pyside/Qt/translations/qtwebengine_locales" -type f ! -name 'en-US.pak' -delete
rm -f "$pyside/Qt/resources/qtwebengine_devtools_resources.pak"
rm -rf "$pyside/Qt/qml" "$pyside/Qt/metatypes" "$pyside/include" "$pyside/glue" "$pyside/doc" \
    "$pyside"/Qt/plugins/{designer,multimedia,qmltooling,sceneparsers,assetimporters,geometryloaders,renderers,renderplugins,sqldrivers,sensors,geoservices,webview,texttospeech,canbus,scxmldatamodel}
for tool in assistant balsam balsamui designer linguist lrelease lupdate qmlformat qmllint qmlls qsb \
    uic rcc deploy; do rm -rf "${pyside:?}/$tool"; done
# uic and rcc are GPL-only (with an exception for their output, not for the
# tools); the pyside6-* commands only start tools that are gone.
rm -rf "${pyside:?}"/pyside6-* "$pyside"/Qt/libexec/{uic,rcc} "$pyside/typesystems"
rm -f "$appdir"/usr/bin/pyside6-* "$appdir"/opt/python*/bin/pyside6-*
# Qt/qml is gone, so the Quick Controls styles, dialogs, templates and Labs
# modules can never be imported; the compositor, UiTools and QML compiler
# libraries serve other Qt tools only.
find "$pyside/Qt/lib" -maxdepth 1 \( \
    -name 'libQt6QuickControls2*' -o -name 'libQt6QuickDialogs2*' -o -name 'libQt6QuickTemplates2*' \
    -o -name 'libQt6Labs*' -o -name 'libQt6QmlCompiler*' -o -name 'libQt6UiTools*' \
    -o -name 'libQt6WaylandCompositor*' -o -name 'libQt6WaylandEglCompositorHwIntegration*' \
    -o -name 'libQt6QuickTest*' -o -name 'libQt6QmlLocalStorage*' -o -name 'libQt6FFmpegStub*' \
    -o -name 'libQt6EglFs*' \) -delete
# GPL-only modules (https://doc.qt.io/qt-6/licensing.html); the app uses none of
# them, and the check further down stops the build if one comes back.
find "$pyside/Qt/lib" -maxdepth 1 \( -name 'libQt6NetworkAuth*' -o -name 'libQt6QuickTimeline*' \
    -o -name 'libQt6CanvasPainter*' \) -delete
# EGLFS (no display server), PDF images and positioning plugins: the app uses
# xcb/Wayland/offscreen only.
rm -rf "$pyside"/Qt/plugins/{wayland-graphics-integration-server,vectorimageformats,egldeviceintegrations,position} \
    "$pyside"/Qt/plugins/imageformats/libqpdf.so \
    "$pyside"/Qt/libexec/{qmlcachegen,qmlimportscanner,qmltyperegistrar}

# python-appimage ships pip/build tooling, Tk and the stdlib test suite; the
# app needs none of them.
stdlib="$(find "$appdir/opt" -maxdepth 3 -type d -name 'python3.*' -path '*/lib/*' | head -n 1)"
[ -n "$stdlib" ] || { echo "Python stdlib not found in AppDir" >&2; exit 1; }
find "$stdlib" -maxdepth 1 \( -name test -o -name tkinter -o -name idlelib -o -name turtledemo \
    -o -name lib2to3 -o -name ensurepip -o -name 'config-*' \) -exec rm -rf {} +
rm -f "$stdlib"/lib-dynload/_tkinter.* "$stdlib"/lib-dynload/_ctypes_test.* \
    "$appdir"/usr/lib/libtcl8*.so* "$appdir"/usr/lib/libtk8*.so*
# readline and gdbm are GPL; libnsl and libcrypt are LGPL. Nothing here uses them,
# nor curses, nor what is left of Tk.
rm -f "$stdlib"/lib-dynload/{readline,_gdbm,_dbm,nis,_crypt,_curses,_curses_panel}.* \
    "$appdir"/usr/lib/lib{readline,gdbm,gdbm_compat,nsl,crypt,ncursesw,panelw,tinfo,Xft,Xrender}.so*
rm -rf "$appdir/usr/share/tcltk"
for name in pip build pyproject_hooks certifi; do
    rm -rf "${stdlib:?}/site-packages/$name" "${stdlib:?}/site-packages/$name"-*.dist-info
done

# Fail the build rather than ship a Qt library or plugin whose dependency was
# pruned above.
command -v readelf >/dev/null || { echo "readelf (binutils) is required" >&2; exit 1; }
missing="$(find "$pyside" -type f \( -name '*.so' -o -name '*.so.*' -o -name QtWebEngineProcess \) -print0 \
    | xargs -0 readelf -d 2>/dev/null \
    | sed -n 's/.*NEEDED.*\[\(libQt6[A-Za-z0-9]*\.so[.0-9]*\)\].*/\1/p' | sort -u \
    | while read -r lib; do [ -e "$pyside/Qt/lib/$lib" ] || echo "$lib"; done)"
[ -z "$missing" ] || { echo "Pruned Qt libraries are still required:" >&2; echo "$missing" >&2; exit 1; }

gpl="$(find "$appdir" \( -name 'libreadline*' -o -name 'libgdbm*' -o -name 'libQt6CanvasPainter*' \
    -o -name 'libQt6Coap*' -o -name 'libQt6Graphs*' -o -name 'libQt6Charts*' -o -name 'libQt6DataVisualization*' \
    -o -name 'libQt6Grpc*' -o -name 'libQt6Protobuf*' -o -name 'libQt6HttpServer*' -o -name 'libQt6Lottie*' \
    -o -name 'libQt6Mqtt*' -o -name 'libQt6NetworkAuth*' -o -name 'libQt6QmlCompiler*' -o -name 'libQt6Quick3D*' \
    -o -name 'libQt6QuickTimeline*' -o -name 'libQt6VirtualKeyboard*' -o -name 'libQt6WaylandCompositor*' \
    -o -path '*/libexec/uic' -o -path '*/libexec/rcc' -o -path '*/bin/pyside6-*' \) )"
[ -z "$gpl" ] || { echo "GPL-only parts in the AppImage:" >&2; echo "$gpl" >&2; exit 1; }

# Compile all Python files once. The AppImage is read-only, so Python would compile the ones without a .pyc again at every
# start. "unchecked-hash": don't compare them with the source dates. PySide6/scripts holds templates that
# are not valid Python.
find "$appdir" -name __pycache__ -type d -prune -exec rm -rf {} +
"$(find "$appdir/opt" -path '*/bin/python3.*' -type f | head -n 1)" -I -m compileall -q -j 0 \
    --invalidation-mode unchecked-hash -x '/PySide6/scripts/' -s "$appdir" \
    "$appdir/arena-7-lighting" "$stdlib" \
    || { echo "Compiling the Python files failed" >&2; exit 1; }

chmod -R a+rX "$appdir"
# The verified appimagetool, extracted so packaging needs no FUSE.
(cd "$work" && ./appimagetool.AppImage --appimage-extract >/dev/null && mv squashfs-root appimagetool)
appimagetool="$work/appimagetool/AppRun"

mkdir -p "$dist"
output="$dist/Arena-7-Lighting-$version-$arch.AppImage"
# zstd 22 costs no start time; block size does (FUSE decompresses whole blocks
# on every launch). 256K blocks measured best on Umbriel's build.
ARCH="$arch" "$appimagetool" --no-appstream --runtime-file "$work/runtime" --comp zstd \
    --mksquashfs-opt -Xcompression-level --mksquashfs-opt 22 \
    --mksquashfs-opt -b --mksquashfs-opt 256K "$appdir" "$output"
chmod +x "$output"
echo "Built $output"
