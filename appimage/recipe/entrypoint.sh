# shellcheck shell=sh
# Run only the bundled interpreter and packages: ignore host PYTHON* variables
# that could shadow the bundled PySide6. gui.py finds ambient.py, arena_rgb.py
# and sampler.py next to itself; the AppImage runtime sets $APPIMAGE, which puts
# gui.py into child-process mode for the ambient daemon (no systemd in an
# AppImage).
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE
export PYTHONNOUSERSITE=1
exec "{{ python-executable }}" -s "$APPDIR/arena_lighting/gui.py" "$@"
