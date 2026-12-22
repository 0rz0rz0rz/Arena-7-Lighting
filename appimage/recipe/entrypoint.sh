# shellcheck shell=sh
# Run only the bundled interpreter and packages: ignore host PYTHON* variables
# that could shadow the bundled PySide6/lupa. main.py sits in
# $APPDIR/arena-7-lighting next to host/ and ui_shared/ (host/paths.py:
# BUNDLED_UI = <app dir>/ui_shared); ARENA_CORE_DIR is the fallback arena_helper
# .load_core() uses to find ambient.py in the bundle. The AppImage runtime sets
# $APPIMAGE, which puts the helper into child-process mode for ambient.py
# (no systemd in an AppImage).
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE
export PYTHONNOUSERSITE=1
export ARENA_CORE_DIR="$APPDIR/arena-7-lighting"
exec "{{ python-executable }}" -s "$APPDIR/arena-7-lighting/main.py" "$@"
