"""The bar widget's logic (bar.luau) with stand-ins for Noctalia and the helper. Needs lupa."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from host_support import lupa

PLUGIN = Path(__file__).resolve().parents[1] / "noctalia-plugin" / "arena-7-lighting"
BAR, HELPER = PLUGIN / "bar.luau", PLUGIN / "lib" / "helper.luau"
STAND_INS = """
calls, view = {}, {}
helper.call = function(command, request, cb) table.insert(calls, { command = command, request = request, cb = cb }) end
function require() return helper end
ui = { row = function(_, children) return children[1] end, glyph = function(p) return p.name end }
barWidget = { setTooltip = function(t) view.tooltip = t end, render = function(g) view.glyph = g end }
"""


@unittest.skipIf(lupa is None, "lupa is required to run the widget")
class BarTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="arena-bar-")
        self.addCleanup(folder.cleanup)
        self.config, self.live = folder.name + "/config.json", folder.name + "/live"
        self.lua = lupa.LuaRuntime()
        self.g = self.lua.globals()
        self.g.noctalia = self.lua.table_from({
            "readFile": lambda p: Path(p).read_text() if os.path.exists(p) else None,
            "fileExists": os.path.exists,
            "nowMs": lambda: 0,
            "state": self.lua.eval("{ get = function(k) return state[k] end, set = function(k, v) state[k] = v end }"),
            "json": self.lua.table_from({"decode": lambda t: self.lua.table_from(json.loads(t), recursive=True)}),
        })
        self.lua.execute("state = {}")
        self.g.helper = self.lua.execute(HELPER.read_text())
        self.lua.execute(STAND_INS)
        self.write(brightness=80, lights_on=True)
        Path(self.live).write_text("#102030 " * 4)
        self.lua.execute(BAR.read_text())
        self.load()

    def load(self, mode="systemd", present=True, writable=True):
        self.answer(config_path=self.config, live=self.live, service=self.lua.table_from({"mode": mode}),
                    device=self.lua.table_from({"present": present, "writable": writable}))

    def write(self, **values):
        Path(self.config).write_text(json.dumps({"global": values}))

    def calls(self):
        return [(c.command, dict(c.request)) for c in self.g.calls.values()]

    def answer(self, error=None, **data):
        """Answer the oldest open helper call."""
        call = self.lua.eval("table.remove(calls, 1)")
        call.cb(self.lua.table_from({"error": error}) if error else None, self.lua.table_from(data))

    def test_scrolling_saves_once_at_a_time_and_ends_on_the_last_value(self):
        self.assertIn("Brightness 80%", self.g.view.tooltip)
        self.g.onScroll("vertical", 1)
        self.g.onScroll("vertical", 1)
        self.g.onScroll("vertical", 2)
        self.g.onScroll("horizontal", 3)
        self.assertEqual(self.calls(), [("set-global", {"brightness": 70})])
        self.assertIn("Brightness 40%", self.g.view.tooltip)
        self.answer()
        self.assertEqual(self.calls(), [("set-global", {"brightness": 40})])
        self.write(brightness=40)
        self.answer()
        self.assertEqual(self.calls(), [])
        self.assertIn("Brightness 40%", self.g.view.tooltip)

    def test_scroll_limits(self):
        self.g.onScroll("vertical", 50)
        self.g.onScroll("vertical", -50)
        self.assertEqual(self.calls(), [("set-global", {"brightness": 10})])
        self.answer()
        self.assertEqual(self.calls(), [("set-global", {"brightness": 100})])

    def test_right_click_switches_off_and_on(self):
        self.assertEqual(self.g.view.glyph, "bulb")
        self.g.onRightClick()
        self.g.onRightClick()  # the first one is still on its way
        self.assertEqual(self.calls(), [("set-global", {"lights_on": False})])
        self.write(brightness=80, lights_on=False)
        Path(self.live).write_text("#000000 " * 4)
        self.answer()
        self.assertEqual(self.g.view.glyph, "bulb-off")
        self.assertIn("switched off", self.g.view.tooltip)
        self.g.onScroll("vertical", 1)
        self.g.onRightClick()
        self.assertEqual(self.calls(), [("set-global", {"lights_on": True})])

    def test_right_click_starts_a_stopped_daemon(self):
        os.unlink(self.live)
        self.g.update()
        self.assertIn("not running", self.g.view.tooltip)
        self.g.onRightClick()
        self.assertEqual(self.calls(), [("set-global", {"lights_on": True})])
        self.answer()
        self.assertEqual(self.calls(), [("service", {"action": "start"})])
        self.answer(success=False, message="no unit")
        self.assertIn("did not start: no unit", self.g.view.tooltip)

    def test_without_the_systemd_service_the_plugin_starts_the_daemon(self):
        os.unlink(self.live)
        self.g.load = None
        self.lua.execute(BAR.read_text())
        self.load(mode="child", writable=False)
        self.assertIn("setup step", self.g.view.tooltip)
        self.g.onRightClick()
        self.answer()
        self.assertEqual((self.g.state.wanted, self.calls()), (1, [("service", {"action": "started"})]))
        self.answer(success=True, device=self.lua.table_from({"present": False}))
        self.assertIn("not connected", self.g.view.tooltip)

    def test_a_failed_save_shows_and_goes_back(self):
        self.g.onScroll("vertical", -1)
        self.answer(error="disk full")
        self.assertIn("disk full", self.g.view.tooltip)
        self.g.onScroll("vertical", -1)
        self.assertEqual(self.calls(), [("set-global", {"brightness": 90})])


if __name__ == "__main__":
    unittest.main()
