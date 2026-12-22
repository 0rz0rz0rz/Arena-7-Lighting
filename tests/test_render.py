"""Render test: the real AppWindow paints Arena's panel.luau in a QtWebEngine view, offscreen.

Mirrors Umbriel-Settings' tests/test_app_render.py and .probes/render_probe.py (step 6):
labels present, zero console/Lua errors, page not blank. Sandboxed XDG dirs +
ARENA_CONFIG_PATH keep the real config untouched; the only daemon call the panel makes is
a read-only status query.
"""

import os
import sys
import time
import unittest
from pathlib import Path

from host_support import HOST_DIR, lupa, sandbox

if str(HOST_DIR.parent) not in sys.path:
    sys.path.insert(0, str(HOST_DIR.parent))

LABELS = ("Left base", "Global", "Presets", "Arena 7 Lighting")


def js(win, script, timeout=5.0):
    from PySide6.QtCore import QEventLoop, QTimer

    result, loop = [], QEventLoop()
    win.view.page().runJavaScript(script, 0, lambda value: (result.append(value), loop.quit()))
    QTimer.singleShot(int(timeout * 1000), loop.quit)
    loop.exec()
    if not result:
        raise RuntimeError("no JavaScript result for %s" % script[:60])
    return result[0]


def pause(ms=100):
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_for_text(app, win, *texts, timeout=60.0):
    deadline = time.monotonic() + timeout
    shown = ""
    while time.monotonic() < deadline:
        app.processEvents()
        shown = js(win, "document.getElementById('root') ? document.getElementById('root').innerText : ''") or ""
        if all(text in shown for text in texts):
            return shown
        pause()
    raise RuntimeError("page never showed %s; it shows: %r" % (texts, shown[:500]))


def painted_colors(app, win, timeout=30.0):
    """Distinct sampled colors of the window, once painting has caught up with the DOM."""
    deadline = time.monotonic() + timeout
    while True:
        image = win.view.grab().toImage()
        colors = {image.pixel(x, y) for x in range(0, image.width(), 37)
                  for y in range(0, image.height(), 29)}
        if len(colors) > 3 or time.monotonic() > deadline:
            return colors
        pause()


@unittest.skipIf(lupa is None, "lupa is required for the app UI host")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sandbox(cls)
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
        # QtWebEngine must be imported before QApplication exists (app_window does it).
        import app_window

        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])
        cls.win = app_window.AppWindow()
        cls.win.resize(1000, 760)
        cls.win.show()
        try:
            wait_for_text(cls.app, cls.win, *LABELS)
        except Exception:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        win = getattr(cls, "win", None)
        if win is None:
            return
        win.close()  # onClose: drops this session's helper callbacks, stops the frame timer
        # Let in-flight helper calls finish (they write inside the sandbox) before the process exits.
        win.scheduler.pool.shutdown(wait=True)
        win.scheduler.slow_pool.shutdown(wait=True)
        win.scheduler.io_pool.shutdown(wait=True)
        win.deleteLater()
        # Delete the page before Python tears down QApplication, or QtWebEngine crashes at exit.
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        cls.app.processEvents()
        cls.win = None

    def test_labels_visible(self):
        shown = js(self.win, "document.getElementById('root').innerText") or ""
        for label in LABELS:
            self.assertIn(label, shown, "page shows: %r" % shown[:300])

    def test_no_console_or_lua_errors(self):
        self.assertEqual(self.win.view.page().console_errors, [])
        self.assertEqual(self.win.host.errors, [])

    def test_page_not_blank(self):
        colors = painted_colors(self.app, self.win)
        self.assertGreater(len(colors), 3, "the page looks blank (%d sampled colors)" % len(colors))


if __name__ == "__main__":
    unittest.main()
