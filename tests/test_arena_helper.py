#!/usr/bin/env python3
"""Unit tests for the Arena 7 Lighting Noctalia plugin helper.

Plain unittest (no pytest). Run: python3 tests/test_arena_helper.py
Everything points at temp dirs via ARENA_CONFIG_PATH / ARENA_PRESETS_PATH;
systemctl is a fake runner (argv recorded, never executed); the device is a
patched arena_rgb.find_hidraw; requests carry dry_run for device-facing
commands. Nothing here touches the real config, presets or /dev.
"""

import json
import os
import re
import sys
import tempfile
import threading
import unittest
from unittest import mock

HELPER_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "noctalia-plugin", "arena-7-lighting")
sys.path.insert(0, HELPER_DIR)
import arena_helper as helper  # noqa: E402


class FakeSystemctl:
    """Stands in for helper.run_service_command; records full argv lists."""

    def __init__(self):
        self.calls = []
        self.is_active_rc = 0

    def __call__(self, cmd, timeout=5):
        self.calls.append(list(cmd))
        if "is-active" in cmd:
            return self.is_active_rc, ""
        return 0, ""


class HelperTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg_path = os.path.join(self.tmp.name, "config.json")
        self.presets_file = os.path.join(self.tmp.name, "presets.json")
        for key, value in (("ARENA_CONFIG_PATH", self.cfg_path),
                           ("ARENA_PRESETS_PATH", self.presets_file)):
            patcher = mock.patch.dict(os.environ, {key: value})
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("APPIMAGE", None)  # restored by the patches above
        patcher = mock.patch.object(helper, "unit_installed", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.systemctl = FakeSystemctl()
        orig_runner = helper.run_service_command
        helper.run_service_command = self.systemctl
        self.addCleanup(setattr, helper, "run_service_command", orig_runner)
        helper.load_core()
        self.arena_rgb = helper._arena_rgb
        patcher = mock.patch.object(self.arena_rgb, "find_hidraw",
                                    return_value=(None, None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cmd(self, command, req=None):
        """Invoke main() in-process like the host does; return (rc, response)."""
        req_path = os.path.join(self.tmp.name, "req.json")
        res_path = os.path.join(self.tmp.name, "res.json")
        with open(req_path, "w") as fh:
            json.dump(req if req is not None else {}, fh)
        rc = helper.main([command, "--request", req_path, "--response", res_path])
        with open(res_path) as fh:
            return rc, json.load(fh)

    def read_cfg(self):
        with open(self.cfg_path) as fh:
            return json.load(fh)

    def write_cfg_raw(self, data):
        with open(self.cfg_path, "w") as fh:
            json.dump(data, fh)


class TestState(HelperTestBase):
    def test_state_shape(self):
        with mock.patch.object(self.arena_rgb, "find_hidraw",
                               return_value=("/dev/hidraw3", "hidraw3")):
            self.systemctl.is_active_rc = 0
            rc, res = self.run_cmd("state")
        self.assertEqual(rc, 0)
        self.assertTrue(res["ok"])
        cfg = res["config"]
        self.assertEqual(cfg["version"], 2)
        self.assertEqual(set(cfg["global"]),
                         {"brightness", "fps", "smoothness", "autostart", "fade_on_lock",
                          "vividness", "lights_on"})
        self.assertEqual(len(cfg["zones"]), 4)
        for z in cfg["zones"]:
            self.assertEqual(set(z), {"style", "color", "hue_offset"})
        self.assertEqual(res["service"]["state"], "running")
        self.assertTrue(res["device"]["present"])
        self.assertEqual(res["device"]["path"], "/dev/hidraw3")
        # No config file was written by a pure state read (it existed already).
        self.assertFalse(os.path.exists(self.cfg_path + ".tmp"))

    def test_state_stopped(self):
        self.systemctl.is_active_rc = 3
        rc, res = self.run_cmd("state")
        self.assertEqual(rc, 0)
        self.assertEqual(res["service"]["state"], "stopped")

    def test_v1_migration_backup(self):
        v1 = {"mode": "static", "zones": [True, False, True, True],
              "brightness": 50, "fps": 12, "smoothness": 40,
              "static_left": [10, 20, 30], "static_right": [40, 50, 60]}
        with open(self.cfg_path, "w") as fh:
            json.dump(v1, fh)
        rc, res = self.run_cmd("state")
        self.assertEqual(rc, 0)
        bak = self.cfg_path + ".v1.bak"
        self.assertTrue(os.path.exists(bak), "v1 backup must be kept")
        with open(bak) as fh:
            self.assertEqual(json.load(fh), v1)
        cfg = self.read_cfg()
        self.assertEqual(cfg["version"], 2)
        self.assertEqual(cfg["zones"][1]["style"], "off")  # zones[1] was false
        self.assertEqual(cfg["zones"][0]["style"], "static")
        self.assertEqual(cfg["zones"][0]["color"], [10, 20, 30])
        self.assertEqual(cfg["global"]["brightness"], 50)
        # The daemon view and the file agree: migration went through
        # ambient.load_config, the same code the daemon uses.
        self.assertEqual(res["config"], cfg)


class TestDamagedConfig(HelperTestBase):
    def test_copy_is_kept_and_the_user_told(self):
        damaged = '{"version": 2 "zones": []}'
        with open(self.cfg_path, "w") as fh:
            fh.write(damaged)
        rc, res = self.run_cmd("state")
        self.assertEqual(rc, 0)
        self.assertIn("config.json.damaged", res["warning"])
        self.run_cmd("set-zone", {"zone": 0, "style": "off"})
        self.assertIsNone(self.run_cmd("state")[1]["warning"])
        with open(self.cfg_path + ".damaged") as fh:
            self.assertEqual(fh.read(), damaged)


    def test_poll_ignores_a_half_saved_file(self):
        with open(self.cfg_path, "w") as fh:
            fh.write('{"version": 2, "glo')
        rc, res = self.run_cmd("service", {"action": "status"})
        self.assertEqual(rc, 0)
        self.assertIsNone(res["config"])
        self.assertFalse(os.path.exists(self.cfg_path + ".damaged"))


class TestSetZone(HelperTestBase):
    def test_set_zone_ok(self):
        rc, res = self.run_cmd("set-zone", {"zone": 1, "style": "static",
                                            "color": [10, 20, 30],
                                            "hue_offset": 90})
        self.assertEqual(rc, 0)
        self.assertTrue(res["ok"])
        z = res["config"]["zones"][1]
        self.assertEqual(z, {"style": "static", "color": [10, 20, 30],
                             "hue_offset": 90})
        self.assertEqual(self.read_cfg(), res["config"])

    def test_set_zone_bad_zone(self):
        rc, res = self.run_cmd("set-zone", {"zone": 4, "style": "off"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])
        self.assertIn("zone", res["error"])
        # Validation happens before any read/write: no config file at all.
        self.assertFalse(os.path.exists(self.cfg_path))

    def test_set_zone_bad_style(self):
        rc, res = self.run_cmd("set-zone", {"zone": 0, "style": "rainbow"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])
        self.assertIn("style", res["error"])

    def test_set_zone_clamps_via_sanitize_rules(self):
        rc, res = self.run_cmd("set-zone", {"zone": 2, "color": [300, -5, 128],
                                            "hue_offset": 400})
        self.assertEqual(rc, 0)
        z = res["config"]["zones"][2]
        self.assertEqual(z["color"], [255, 0, 128])
        self.assertEqual(z["hue_offset"], 359)

    def test_atomic_write_leaves_no_tmp(self):
        self.run_cmd("set-zone", {"zone": 0, "style": "cycle"})
        self.assertFalse(os.path.exists(self.cfg_path + ".tmp"))
        self.assertTrue(os.path.isfile(self.cfg_path))


class TestSetGlobal(HelperTestBase):
    def test_clamping(self):
        rc, res = self.run_cmd("set-global", {"brightness": 150, "fps": 0,
                                              "smoothness": -5,
                                              "autostart": True})
        self.assertEqual(rc, 0)
        g = res["config"]["global"]
        self.assertEqual(g["brightness"], 100)
        self.assertEqual(g["fps"], 1)
        self.assertEqual(g["smoothness"], 0)
        self.assertTrue(g["autostart"])

    def test_partial_update_keeps_other_keys(self):
        self.run_cmd("set-global", {"fps": 20, "brightness": 40})
        rc, res = self.run_cmd("set-global", {"fps": 45})
        g = res["config"]["global"]
        self.assertEqual(g["fps"], 30)
        self.assertEqual(g["brightness"], 40)


    def test_autostart_switches_the_service(self):
        for wanted, action in ((True, "enable"), (False, "disable")):
            rc, res = self.run_cmd("set-global", {"autostart": wanted})
            self.assertEqual(rc, 0)
            self.assertEqual(self.systemctl.calls[-1],
                             ["systemctl", "--user", action, "arena-7-lighting.service"])
            self.assertEqual(res["config"]["global"]["autostart"], wanted)

    def test_failed_autostart_is_reported_and_not_saved(self):
        with mock.patch.object(helper, "run_service_command",
                               return_value=(1, "unit not found")):
            rc, res = self.run_cmd("set-global", {"autostart": True})
        self.assertEqual(rc, 1)
        self.assertIn("unit not found", res["error"])
        self.assertFalse(self.run_cmd("state")[1]["config"]["global"]["autostart"])


class TestParallelSaves(HelperTestBase):
    def test_no_change_is_lost(self):
        def work(zone):
            for hue in range(1, 21):
                req = os.path.join(self.tmp.name, "req-%d" % zone)
                with open(req, "w") as fh:
                    json.dump({"zone": zone, "hue_offset": hue}, fh)
                results.append(helper.run(["set-zone", "--request", req,
                                           "--response", req + ".res"]))
        results = []
        threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertTrue(all(json.loads(r)["ok"] for r in results))
        self.assertEqual([z["hue_offset"] for z in self.read_cfg()["zones"]], [20] * 4)


class TestQuickAll(HelperTestBase):
    def test_quick_all_off(self):
        rc, res = self.run_cmd("quick-all", {"style": "off"})
        self.assertEqual(rc, 0)
        self.assertEqual([z["style"] for z in res["config"]["zones"]],
                         ["off"] * 4)
        self.assertEqual(self.read_cfg(), res["config"])

    def test_quick_all_bad_style(self):
        rc, res = self.run_cmd("quick-all", {"style": "party"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])


class TestPresets(HelperTestBase):
    def test_save_list_delete_apply(self):
        self.run_cmd("set-zone", {"zone": 0, "style": "static",
                                  "color": [1, 2, 3]})
        rc, res = self.run_cmd("preset-save", {"name": "Movie"})
        self.assertEqual(rc, 0)
        self.assertEqual(res["names"], ["Movie"])
        self.assertTrue(os.path.isfile(self.presets_file))

        self.run_cmd("set-zone", {"zone": 0, "color": [9, 9, 9]})
        rc, res = self.run_cmd("preset-apply", {"name": "Movie"})
        self.assertEqual(rc, 0)
        self.assertEqual(res["config"]["zones"][0]["color"], [1, 2, 3])
        self.assertEqual(self.read_cfg(), res["config"])

        rc, res = self.run_cmd("preset-list")
        self.assertEqual(rc, 0)
        self.assertIn("Movie", res["presets"])

        rc, res = self.run_cmd("preset-delete", {"name": "Movie"})
        self.assertEqual(rc, 0)
        self.assertEqual(res["names"], [])
        rc, res = self.run_cmd("preset-delete", {"name": "Movie"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])

    def test_damaged_file_is_never_overwritten(self):
        damaged = '{"Movie": {"version": 2}, oops'
        with open(self.presets_file, "w") as fh:
            fh.write(damaged)
        rc, res = self.run_cmd("preset-save", {"name": "New"})
        self.assertEqual(rc, 1)
        self.assertIn("presets.json", res["error"])
        with open(self.presets_file) as fh:
            self.assertEqual(fh.read(), damaged)

    def test_apply_keeps_the_login_setting(self):
        self.run_cmd("preset-save", {"name": "Look"})  # saved with autostart off
        self.run_cmd("set-global", {"autostart": True})
        rc, res = self.run_cmd("preset-apply", {"name": "Look"})
        self.assertEqual(rc, 0)
        self.assertTrue(res["config"]["global"]["autostart"])

    def test_save_needs_name(self):
        rc, res = self.run_cmd("preset-save", {"name": "  "})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])

    def test_apply_missing_preset(self):
        rc, res = self.run_cmd("preset-apply", {"name": "nope"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])


class TestService(HelperTestBase):
    def test_argv_start_stop_status(self):
        rc, res = self.run_cmd("service", {"action": "start"})
        self.assertEqual(rc, 0)
        self.assertTrue(res["success"])
        self.assertEqual(self.systemctl.calls[-1],
                         ["systemctl", "--user", "start",
                          "arena-7-lighting.service"])
        self.run_cmd("service", {"action": "stop"})
        self.assertEqual(self.systemctl.calls[-1],
                         ["systemctl", "--user", "stop",
                          "arena-7-lighting.service"])
        self.systemctl.is_active_rc = 3
        rc, res = self.run_cmd("service", {"action": "status"})
        self.assertEqual(rc, 0)
        self.assertEqual(res["state"], "stopped")
        self.assertEqual(self.systemctl.calls[-1],
                         ["systemctl", "--user", "is-active",
                          "arena-7-lighting.service"])

    def test_bad_action(self):
        rc, res = self.run_cmd("service", {"action": "restart"})
        self.assertEqual(rc, 1)
        self.assertFalse(res["ok"])


class TestProbeAndDryRun(HelperTestBase):
    def test_probe_dry_run(self):
        with mock.patch.object(self.arena_rgb, "find_hidraw",
                               return_value=(None, None)):
            rc, res = self.run_cmd("probe", {"dry_run": True})
        self.assertEqual(rc, 0)
        self.assertTrue(res["ok"])
        self.assertFalse(res["device"]["present"])
        self.assertTrue(res["dry_run"])

    def test_dry_run_still_writes_config(self):
        rc, res = self.run_cmd("set-zone", {"dry_run": True, "zone": 3,
                                            "style": "breath"})
        self.assertEqual(rc, 0)
        self.assertEqual(res["config"]["zones"][3]["style"], "breath")
        self.assertEqual(self.read_cfg()["zones"][3]["style"], "breath")


class TestLightsOn(HelperTestBase):
    def test_switch_survives_a_preset(self):
        self.run_cmd("preset-save", {"name": "Look"})
        _rc, res = self.run_cmd("set-global", {"lights_on": False, "vividness": 250})
        self.assertEqual((res["config"]["global"]["lights_on"], res["config"]["global"]["vividness"]), (False, 100))
        _rc, res = self.run_cmd("preset-apply", {"name": "Look"})
        self.assertEqual((res["config"]["global"]["lights_on"], res["config"]["global"]["vividness"]), (False, 0))


class TestPickerColors(HelperTestBase):
    def test_recent_colors_newest_first_without_doubles(self):
        for red in list(range(10)) + [5]:
            _rc, res = self.run_cmd("set-zone", {"zone": 0, "color": [red, 0, 0]})
        self.assertEqual(res["colors"]["recent"][:3], ["#050000", "#090000", "#080000"])
        self.assertEqual(len(res["colors"]["recent"]), helper.MAX_RECENT)
        self.assertEqual(self.run_cmd("state")[1]["colors"], res["colors"])

    def test_favorites_add_remove_and_limit(self):
        for i in range(helper.MAX_FAVORITES):
            rc, res = self.run_cmd("favorite-color", {"color": "#0000%02x" % (i + 10), "on": True})
            self.assertEqual(rc, 0)
        self.assertEqual(res["colors"]["favorites"][0], "#00000A")
        rc, res = self.run_cmd("favorite-color", {"color": "#FFFFFF", "on": True})
        self.assertEqual((rc, "Remove one first" in res["error"]), (1, True))
        _rc, res = self.run_cmd("favorite-color", {"color": "#00000a", "on": False})
        self.assertNotIn("#00000A", res["colors"]["favorites"])

    def test_damaged_colors_do_not_block_a_change(self):
        path = os.path.join(self.tmp.name, "colors.json")
        with open(path, "w") as fh:
            fh.write("{oops")
        rc, res = self.run_cmd("set-zone", {"zone": 1, "color": [1, 2, 3]})
        self.assertEqual((rc, res["colors"]["recent"]), (0, ["#010203"]))
        self.assertTrue(os.path.exists(path + ".damaged"))


class TestIdentify(HelperTestBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("APPIMAGE", None)

    def test_request_reaches_the_daemon(self):
        rc, _res = self.run_cmd("identify", {"zone": 2})
        path = helper._ambient.runtime_path(self.cfg_path, "identify")
        self.assertEqual((rc, helper._ambient.take_identify(path)), (0, 2))
        self.assertIsNone(helper._ambient.take_identify(path))

    def test_needs_the_daemon_and_a_real_zone(self):
        self.assertEqual(self.run_cmd("identify", {"zone": 4})[0], 1)
        self.systemctl.is_active_rc = 3
        rc, res = self.run_cmd("identify", {"zone": 1})
        self.assertEqual((rc, "Start the lights" in res["error"]), (1, True))


class TestIcons(unittest.TestCase):
    def test_icon_names_exist(self):
        # Noctalia logs a warning on every redraw for a name it does not know.
        core = os.path.join(HELPER_DIR, "..", "..", "arena-7-lighting")
        with open(os.path.join(core, "host", "web", "fonts", "tabler-map.json")) as fh:
            known = json.load(fh)
        used = set()
        for name in ("bar.luau", "panel.luau", "service.luau", "plugin.toml"):
            with open(os.path.join(HELPER_DIR, name)) as fh:
                for line in fh:
                    if re.search(r"glyph|^icon", line):
                        used.update(re.findall(r'"([a-z][a-z0-9-]*)"', line))
        used -= {"ghost", "sm", "ambient", "cycle", "off", "center", "running", "primary",
                 "on_surface_variant", "preset-delete", "outline"}  # other strings on those lines
        self.assertIn("bulb", used)
        self.assertEqual({n for n in used if n not in known}, set())


class TestCliContract(HelperTestBase):
    def test_missing_command(self):
        req_path = os.path.join(self.tmp.name, "req.json")
        res_path = os.path.join(self.tmp.name, "res.json")
        rc = helper.main(["--request", req_path, "--response", res_path])
        self.assertEqual(rc, 1)
        with open(res_path) as fh:
            self.assertFalse(json.load(fh)["ok"])

    def test_null_request(self):
        rc, res = self.run_cmd("state")
        req_path = os.path.join(self.tmp.name, "null.json")
        res_path = os.path.join(self.tmp.name, "res.json")
        with open(req_path, "w") as fh:
            fh.write("null")
        rc = helper.main(["state", "--request", req_path, "--response", res_path])
        self.assertEqual(rc, 1)

    def test_unreadable_request(self):
        res_path = os.path.join(self.tmp.name, "res.json")
        rc = helper.main(["state", "--response", res_path,
                          "--request", os.path.join(self.tmp.name, "no.json")])
        self.assertEqual(rc, 1)
        with open(res_path) as fh:
            res = json.load(fh)
        self.assertFalse(res["ok"])
        self.assertIn("unreadable request", res["error"])


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    skipped = len(getattr(result, "skipped", []))
    passed = (result.testsRun - len(result.failures) - len(result.errors)
              - skipped)
    print("passed=%d failed=%d errors=%d skipped=%d"
          % (passed, len(result.failures), len(result.errors), skipped))
    sys.exit(0 if result.wasSuccessful() else 1)