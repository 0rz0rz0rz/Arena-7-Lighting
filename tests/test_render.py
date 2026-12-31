"""Render test: the real AppWindow paints Arena's panel.luau in a QtWebEngine view, offscreen.

Mirrors Umbriel-Settings' tests/test_app_render.py and .probes/render_probe.py (step 6):
labels present, zero console/Lua errors, page not blank. Sandboxed XDG dirs +
ARENA_CONFIG_PATH keep the real config untouched; the only daemon call the panel makes is
a read-only status query.
"""

import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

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


def close_window(app, win):
    win.close()  # onClose: drops this session's helper callbacks, stops the frame timer
    # Let in-flight helper calls finish (they write inside the sandbox) before the process exits.
    win.scheduler.pool.shutdown(wait=True)
    win.scheduler.slow_pool.shutdown(wait=True)
    win.scheduler.io_pool.shutdown(wait=True)
    win.deleteLater()
    # Delete the page before Python tears down QApplication, or QtWebEngine crashes at exit.
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@unittest.skipIf(lupa is None, "lupa is required for the app UI host")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sandbox(cls)
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
        # QtWebEngine must be imported before QApplication exists (app_window does it).
        import app_window

        from PySide6.QtWidgets import QApplication

        cls.app_window = app_window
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
        close_window(cls.app, win)
        cls.win = None

    def test_labels_visible(self):
        shown = js(self.win, "document.getElementById('root').innerText") or ""
        for label in LABELS:
            self.assertIn(label, shown, "page shows: %r" % shown[:300])

    def test_no_button_for_the_plugin_settings(self):
        self.assertFalse(js(self.win, "!!document.querySelector('[data-key=\"settings\"]')"))  # they are Noctalia's

    def test_no_console_or_lua_errors(self):
        self.assertEqual(self.win.view.page().console_errors, [])
        self.assertEqual(self.win.host.errors, [])

    def test_page_not_blank(self):
        colors = painted_colors(self.app, self.win)
        self.assertGreater(len(colors), 3, "the page looks blank (%d sampled colors)" % len(colors))

    def test_picking_a_zone_shows_only_the_controls_of_its_style(self):
        def pick(zone, style):
            js(self.win, """(() => {
                document.querySelector('[data-key="zone:%d"]').click(); return 1 })()""" % zone)
            pause(300)
            js(self.win, """(() => { const s = document.querySelector('[data-key="style:%d"]');
                s.selectedIndex = %d; s.dispatchEvent(new Event('change')); return 1 })()""" % (zone, style))
            pause(500)
            return js(self.win, """[!!document.querySelector('.picker'),
                !!document.querySelector('[data-key="slider:hue:%d"]')].join()""" % zone)

        self.assertEqual(pick(2, 1), "true,false")   # static: color only
        self.assertEqual(pick(2, 2), "false,true")   # cycle: hue only
        self.assertEqual(pick(2, 0), "false,false")  # ambient: neither
        self.assertEqual(self.win.host.errors, [])

    def test_speaker_drawing_follows_the_picked_zone_and_its_color(self):
        def look(zone):
            js(self.win, "(() => { document.querySelector('[data-key=\"zone:%d\"]').click(); return 1 })()" % zone)
            pause(500)
            return json.loads(js(self.win, """JSON.stringify([0, 1, 2, 3].map(z => {
                const i = document.querySelector(`[data-key="zone:${z}"] img`);
                return [decodeURIComponent(new URL(i.src).pathname), i.naturalWidth] }))"""))

        for zone in (1, 2, 3, 0, 1):
            pictures = look(zone)
            for z, (path, width) in enumerate(pictures):
                self.assertGreater(width, 0, "%s did not load" % path)
                ElementTree.parse(path)
                self.assertEqual("-picked" in path, z == zone, path)
        # Clicking around must not pile up files: at most the current and the previous one per zone.
        folder = os.path.dirname(pictures[0][0])
        self.assertLessEqual(len([n for n in os.listdir(folder) if n.endswith(".svg")]), 8)
        self.assertEqual(self.win.host.errors, [])

    def test_drawing_shows_the_colors_on_the_speakers(self):
        def fill():
            return js(self.win, """getComputedStyle(document.querySelector('[data-key="light:3"]')).backgroundColor""")

        import ambient
        helper = self.win.api._helpers and list(self.win.api._helpers.values())[0]
        self.assertTrue(helper, "the panel has not used the helper yet")
        with patch.object(helper, "service_status", lambda: {"state": "running"}):
            live = ambient.LiveColors(ambient.runtime_path(os.environ["ARENA_CONFIG_PATH"], "live"))
            try:
                seen = []
                for color in ((255, 0, 0), (0, 0, 255), (0, 0, 0)):
                    live.publish([color] * 4, time.monotonic() + len(seen))
                    pause(3600 if not seen else 400)  # the first one waits for the 3 s status poll
                    seen.append(fill())
            finally:
                live.close()
            self.assertEqual(seen[2], "rgb(18, 22, 27)")  # dark: just the background
            red, blue = ([int(n) for n in text[4:-1].split(",")] for text in seen[:2])
            self.assertGreater(red[0], 150)
            self.assertGreater(blue[2], 150)
        self.assertEqual(self.win.host.errors, [])

    def test_a_kept_color_becomes_a_swatch(self):
        js(self.win, """(() => { document.querySelector('[data-key="zone:0"]').click(); return 1 })()""")
        pause(300)
        js(self.win, """(() => { const s = document.querySelector('[data-key="style:0"]');
            s.selectedIndex = 1; s.dispatchEvent(new Event('change')); return 1 })()""")
        pause(500)
        count = "document.querySelectorAll('.swatch').length"
        before = js(self.win, count)
        for expected in (before + 1, before):  # keep, then remove
            js(self.win, """(() => { document.querySelector('[data-key="favorite"]').click(); return 1 })()""")
            pause(500)
            self.assertEqual(js(self.win, count), expected)

    def preset(self, action, name=""):
        js(self.win, """(() => {
            const input = document.querySelector('[data-key^="preset-name"]');
            if (%r) { input.value = %r; input.dispatchEvent(new Event('input')); }
            const b = document.querySelector('[data-key="preset-%s"]'); b.click(); return 1 })()"""
           % (name, name, action))
        pause(400)
        path = os.path.join(os.path.dirname(os.environ["ARENA_CONFIG_PATH"]), "presets.json")
        with open(path) as fh:
            return json.load(fh)

    def test_replacing_and_deleting_a_preset_need_a_second_click(self):
        self.assertEqual(list(self.preset("save", "Look")), ["Look"])
        before = self.preset("save", "Look")  # asks only
        self.assertIn("Replace?", js(self.win, "document.body.innerText"))
        self.assertEqual(before, self.preset("save"))
        self.assertNotIn("Replace?", js(self.win, "document.body.innerText"))
        self.assertEqual(list(self.preset("delete")), ["Look"])
        self.assertEqual(self.preset("delete"), {})

    def test_start_and_stop_buttons_run_the_daemon(self):
        """Clicks the real button: 0.4.0 shipped with one that only raised an error."""
        with patch.dict(os.environ, {"ARENA_CHILD_CMD": "sleep 60", "APPIMAGE": "/tmp/arena-test.AppImage"}):
            pid_file = os.path.join(os.path.dirname(os.environ["ARENA_CONFIG_PATH"]), "daemon.pid")
            click = """(() => { document.querySelector('[data-key="service"]').click(); return 1 })()"""
            label = """document.querySelector('[data-key="service"]').innerText.trim().split('\\n').pop()"""  # after the icon
            for expected, running in (("Stop", True), ("Start", False)):
                js(self.win, click)
                deadline = time.monotonic() + 6
                while js(self.win, label) != expected and time.monotonic() < deadline:
                    pause()
                self.assertEqual((js(self.win, label), os.path.exists(pid_file)), (expected, running),
                                 self.win.host.errors)
        self.assertEqual(self.win.host.errors, [])

    def test_the_app_offers_no_start_with_noctalia(self):
        shown = js(self.win, "document.getElementById('root').innerText")
        self.assertIn("Fade out when locked or asleep", shown)
        self.assertNotIn("Start with Noctalia", shown)

    def test_changes_made_elsewhere_show_up(self):
        path = os.environ["ARENA_CONFIG_PATH"]
        with open(path) as fh:
            cfg = json.load(fh)
        cfg["global"]["brightness"] = 37
        with open(path, "w") as fh:
            json.dump(cfg, fh)
        wait_for_text(self.app, self.win, "37%", timeout=8)

    def test_failed_load_shows_the_error_and_a_retry(self):
        with patch.dict(os.environ, {"ARENA_CONFIG_PATH": "/dev/null/config.json"}):
            fresh = self.app_window.AppWindow()
            try:
                fresh.show()
                shown = wait_for_text(self.app, fresh, "Try again", timeout=15)
                self.assertNotIn("Loading", shown)
                self.assertIn("/dev/null", shown)
            finally:
                close_window(self.app, fresh)


if __name__ == "__main__":
    unittest.main()
