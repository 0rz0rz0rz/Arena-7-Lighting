"""The Noctalia plugin as the community store installs it: its folder alone, outside this repo and without the
systemd service. Plus the logic of service.luau, with stand-ins for Noctalia (needs lupa)."""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import unittest

from host_support import PLUGIN_DIR, ROOT, lupa, sandbox

NO_STREAM = """
streams, logged, state, watchers, calls = {}, {}, {}, {}, {}
noctalia = {
  pluginDir = function() return "/p/it's here" end, pluginDataDir = function() return "/data" end,
  runStream = function(command, onLine) table.insert(streams, command) return true end,
  log = function(text) table.insert(logged, text) end,
  nowMs = function() return 0 end,
  state = { get = function(k) return state[k] end, watch = function(k, fn) watchers[k] = fn end,
            set = function(k, v) state[k] = v if watchers[k] then watchers[k](v) end end },
}
"""


class StandaloneFolderTests(unittest.TestCase):
    def setUp(self):
        self.root = sandbox(self)
        self.plugin = self.root / "store" / "arena-7-lighting"
        shutil.copytree(PLUGIN_DIR, self.plugin, ignore=shutil.ignore_patterns("__pycache__"))

    def helper(self, command, request=None, **env):
        req, res = self.root / "req.json", self.root / "res.json"
        req.write_text(json.dumps(request or {}))
        merged = {k: v for k, v in os.environ.items() if k not in ("APPIMAGE", "ARENA_CORE_DIR")}
        subprocess.run([sys.executable, "-Xpycache_prefix=" + str(self.root / "pycache"),
                        str(self.plugin / "arena_helper.py"), command, "--request", str(req), "--response", str(res)],
                       env={**merged, **env}, cwd=self.root, check=True, timeout=30, capture_output=True)
        return json.loads(res.read_text())

    def test_the_helper_finds_everything_in_its_folder(self):
        result = self.helper("state")
        self.assertEqual(result["service"], {"state": "stopped", "autostart": None, "mode": "child"})
        self.assertIn("writable", result["device"])
        self.helper("set-global", {"autostart": True})
        self.assertTrue(self.helper("state")["config"]["global"]["autostart"])
        self.assertFalse(list(self.plugin.rglob("__pycache__")), "wrote into the plugin folder")

    def test_the_stream_runs_the_bundled_daemon(self):
        # The real ambient.py must never start here, it would take over the speakers: only print its arguments.
        code = ("import os, sys; sys.argv = ['h', 'daemon']; sys.path.insert(0, %r); import arena_helper as h; "
                "os.execvp = lambda f, argv: print(*argv[1:], sep='\\n'); h.main(['daemon'])" % str(self.plugin))
        out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=30,
                             env={k: v for k, v in os.environ.items() if k not in ("APPIMAGE", "ARENA_CHILD_CMD")})
        self.assertEqual(out.stdout.split("\n")[:-1], [
            str(self.plugin / "arena_core" / "ambient.py"), "--config", str(self.root / "config.json"),
            "--parent", str(os.getpid())],
            out.stderr)


class PackageTests(unittest.TestCase):
    def test_copies_match_their_sources(self):
        check = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_plugin_core.py"), "--check"],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr + "run tools/sync_plugin_core.py")

    def test_the_catalog_matches(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import catalog
        self.assertEqual(catalog.CATALOG.read_text(encoding="utf-8"), catalog.render(), "run tools/catalog.py")

    def test_the_old_plugin_path_still_works(self):
        self.assertTrue((ROOT / "noctalia-plugin" / "arena-7-lighting" / "plugin.toml").is_file())

    def test_readme_names_the_manifest_version(self):
        manifest = tomllib.loads((PLUGIN_DIR / "plugin.toml").read_text())
        self.assertIn("| Version | `%s` |" % manifest["version"], (PLUGIN_DIR / "README.md").read_text())

    def test_readme_links_only_to_what_is_shipped(self):
        for target in re.findall(r"\]\(([^)]+)\)", (PLUGIN_DIR / "README.md").read_text()):
            if not target.startswith(("https://", "#")):
                self.assertTrue((PLUGIN_DIR / target).is_file(), target)


@unittest.skipIf(lupa is None, "lupa is required to run the service entry")
class ServiceEntryTests(unittest.TestCase):
    def start(self, wanted=None):
        self.lua = lupa.LuaRuntime()
        self.lua.execute(NO_STREAM)
        self.g = self.lua.globals()
        self.g.state.wanted = wanted
        self.g.helper = self.lua.execute((PLUGIN_DIR / "lib" / "helper.luau").read_text())
        self.lua.execute("function require() return helper end\n"
                         "helper.call = function(c, r, cb) table.insert(calls, { command = c, action = r.action, cb = cb }) end")
        self.lua.execute((PLUGIN_DIR / "service.luau").read_text())

    def answer_state(self, mode, autostart):
        reply = {"service": {"mode": mode}, "config": {"global": {"autostart": autostart}}}
        self.g.calls[1].cb(None, self.lua.table_from(reply, recursive=True))

    def test_starts_by_itself_only_when_asked_to_and_without_the_unit(self):
        for mode, autostart, streams in (("child", True, 1), ("child", False, 0), ("systemd", True, 0)):
            self.start()
            self.answer_state(mode, autostart)
            self.assertEqual(len(self.g.streams), streams, (mode, autostart))

    def test_command_is_quoted(self):
        self.start(wanted=1)
        self.assertEqual(self.g.streams[1], "exec python3 -X'pycache_prefix=/data/pycache' "
                                            "'/p/it'\\''s here/arena_helper.py' daemon 2>&1")

    def test_start_and_stop_from_a_panel_and_a_reload_in_between(self):
        self.start()
        self.answer_state("child", False)
        self.g.helper.startLights(True, False, None)
        self.assertEqual((len(self.g.streams), self.g.calls[2].action), (1, "started"))
        self.start(wanted=1)  # a reload: Noctalia ended the stream
        self.assertEqual((len(self.g.streams), len(self.g.calls)), (1, 0))
        self.g.helper.stopLights(True, False, None)
        self.assertEqual((self.g.state.wanted, self.g.calls[1].action), (False, "stop"))
        self.start(wanted=False)
        self.assertEqual((len(self.g.streams), len(self.g.calls)), (0, 0))

    def test_the_app_and_systemd_need_no_stream(self):
        self.start()
        for child_mode, is_app in ((True, True), (False, False)):
            self.g.helper.startLights(child_mode, is_app, None)
        self.assertEqual(len(self.g.streams), 0)
        self.assertEqual([c.action for c in list(self.g.calls.values())[1:]], ["start", "start"])


if __name__ == "__main__":
    unittest.main()
