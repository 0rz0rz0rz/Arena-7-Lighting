#!/usr/bin/env python3
"""Entry point of the standalone app: Arena's shared Luau UI (panel.luau) in a QtWebEngine view.

Mirrors Umbriel-Settings' app.py: QApplication -> single-instance guard -> window icon -> AppWindow
-> show -> signal handling -> exec. Never starts or stops the daemon: the panel only queries status.

--selftest keeps the old gui.py interface: render offscreen (QT_QPA_PLATFORM=offscreen), wait for
the panel labels, save a PNG to $ARENA_SELFTEST_OUT (default /tmp/opencode/arena-selftest.png),
print the path and the resolved theme source, exit 0 without the event loop. Reused by the
AppImage check (plan step 8).
"""

import argparse
import os
import sys
import time
import traceback

# Plain imports from this dir, the way gui.py imported ambient.py (the hyphen blocks package import).
PKG_DIR = os.path.dirname(os.path.abspath(__file__))
if PKG_DIR not in sys.path:
    sys.path.insert(0, PKG_DIR)

import app_window  # noqa: E402  (QtWebEngine must load before QApplication exists)
import instance  # noqa: E402

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP_NAME = "Arena 7 Lighting"
SELFTEST_PNG_DEFAULT = "/tmp/opencode/arena-selftest.png"
LABELS = ("Left base", "Global", "Presets", "Arena 7 Lighting")


def app_icon():
    """The window icon: the PNG the .desktop's Icon= points at, bundled next to main.py in the
    AppImage, or $ARENA_APP_ICON. None when not found (the window keeps Qt's default icon)."""
    candidates = [os.environ.get("ARENA_APP_ICON"),
                  os.path.join(PKG_DIR, "arena-7-lighting.png"),
                  os.path.join(os.path.dirname(PKG_DIR), "appimage", "recipe", "arena-7-lighting.png")]
    for path in candidates:
        if path and os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    return None


# -- selftest helpers (from .probes/render_probe.py, step 6) --------------------------------------

def _js(win, script, timeout=5.0):
    result, loop = [], QEventLoop()
    win.view.page().runJavaScript(script, 0, lambda value: (result.append(value), loop.quit()))
    QTimer.singleShot(int(timeout * 1000), loop.quit)
    loop.exec()
    if not result:
        raise RuntimeError(f"no JavaScript result for {script[:60]}")
    return result[0]


def _pause(ms=100):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _wait_for_text(app, win, *texts, timeout=60.0):
    deadline = time.monotonic() + timeout
    shown = ""
    while time.monotonic() < deadline:
        app.processEvents()
        shown = _js(win, "document.getElementById('root') ? document.getElementById('root').innerText : ''") or ""
        if all(text in shown for text in texts):
            return shown
        _pause()
    raise RuntimeError(f"page never showed {texts}; it shows: {shown[:500]!r}")


def _painted_colors(app, win, timeout=30.0):
    """Distinct sampled colors of the window, once painting has caught up with the DOM."""
    deadline = time.monotonic() + timeout
    while True:
        image = win.view.grab().toImage()
        colors = {image.pixel(x, y) for x in range(0, image.width(), 37) for y in range(0, image.height(), 29)}
        if len(colors) > 3 or time.monotonic() > deadline:
            return colors
        _pause()


def selftest():
    """Render the real window offscreen and save a PNG. Reads the real lighting config and the
    real Noctalia colors; the only daemon call is the panel's read-only status query."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    out = os.environ.get("ARENA_SELFTEST_OUT", SELFTEST_PNG_DEFAULT)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    win = app_window.AppWindow()
    win.show()
    try:
        _wait_for_text(app, win, *LABELS)
        console_errors, lua_errors = win.view.page().console_errors, win.host.errors
        print("labels found:", ", ".join(LABELS))
        print("console_errors:", console_errors)
        print("host.errors:", lua_errors)
        assert console_errors == [], f"console errors: {console_errors}"
        assert lua_errors == [], f"lua errors: {lua_errors}"
        painted = _painted_colors(app, win)
        assert len(painted) > 3, f"the page looks blank ({len(painted)} sampled colors)"
        assert win.view.grab().save(out), f"grab did not save to {out}"
        # What the window actually resolved, same order as Theme.refresh(): palette file -> KDE
        # scheme -> Qt palette.
        from noctalia_theme import load_roles
        from theme import palette_roles
        _roles, source = load_roles(palette_roles(win.theme.palette_source()))
        print(f"theme source: {source}")
        print(f"PNG: {out}")
        return 0
    except Exception as error:
        traceback.print_exc()
        print(f"selftest FAILED: {error}", file=sys.stderr)
        return 1
    finally:
        win.close()  # onClose: drops this session's helper callbacks, stops the frame timer
        # Let in-flight helper calls finish before the process exits.
        win.scheduler.pool.shutdown(wait=True)
        win.scheduler.slow_pool.shutdown(wait=True)
        win.scheduler.io_pool.shutdown(wait=True)
        win.deleteLater()
        # Delete the page before Python tears down QApplication, or QtWebEngine crashes at exit.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def run():
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("arena-7-lighting")  # Wayland app id, no install needed (gui.py's line)
    # A launcher's activation token lets the running window take the focus on Wayland.
    server = instance.claim({"token": os.environ.get("XDG_ACTIVATION_TOKEN", "")})
    if server is None:
        return 0  # the running window was raised instead
    app.instance_server = server
    icon = app_icon()
    if icon is not None:
        app._arena_icon = icon  # keep a reference; QApplication owns the C++ icon
        app.setWindowIcon(icon)
    try:
        win = app_window.AppWindow()
    except Exception:
        traceback.print_exc()
        return 1
    app_window.quit_on_signals(app, win)
    server.activated.connect(lambda _message: (win.raise_(), win.activateWindow()))
    win.show()
    status = app.exec()
    # Python still waits for running helper calls before it exits: a launch meanwhile must raise
    # this closing window's replacement, not hand over to a closing one.
    server.server.close()
    return status


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="Arena 7 Lighting control window (webview of the shared Luau UI).")
    parser.add_argument("--selftest", action="store_true",
                        help="Render offscreen, save a PNG to $ARENA_SELFTEST_OUT and exit.")
    args = parser.parse_args(argv)
    return selftest() if args.selftest else run()


if __name__ == "__main__":
    sys.exit(main())