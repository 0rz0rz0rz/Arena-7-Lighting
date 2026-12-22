"""Child-mode test: with $APPIMAGE set, Start/Stop/status spawn and watch ambient.py as a
child (fake ARENA_CHILD_CMD stand-in); without it, the systemctl path is taken and no child
is spawned. Step 3 check, ported to unittest; the real daemon is never touched.
"""

import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from host_support import HELPER, fake_daemon, load_helper, pid_alive, sandbox, wait_for_pid


def call_service(mod, root, action):
    req = root / "req.json"
    res = root / ("res-%s.json" % action)
    req.write_text(json.dumps({"action": action}))
    mod.run(["service", "--request", str(req), "--response", str(res)])
    return json.loads(res.read_text())


class ChildModeTests(unittest.TestCase):
    def setUp(self):
        self.root = sandbox(self)
        self.script, self.pid_file = fake_daemon(self.root)
        self.mod = load_helper()

    def test_start_status_stop_lifecycle(self):
        with patch.dict(os.environ, {"APPIMAGE": "/tmp/arena-test.AppImage",
                                     "ARENA_CHILD_CMD": str(self.script)}):
            result = call_service(self.mod, self.root, "start")
            self.assertTrue(result["ok"] and result["success"])
            pid = wait_for_pid(self.pid_file)
            self.assertIsNotNone(pid, "the fake daemon never wrote its pid file")
            self.assertTrue(pid_alive(pid), "child process did not spawn (pid=%s)" % pid)
            self.assertIsNotNone(self.mod._child_proc, "module-level child handle not set")

            result = call_service(self.mod, self.root, "status")  # second run(), same module
            self.assertEqual(result["state"], "running")

            result = call_service(self.mod, self.root, "stop")
            self.assertTrue(result["ok"] and result["success"])
            self.assertFalse(pid_alive(pid), "child process survived stop (pid=%s)" % pid)

            result = call_service(self.mod, self.root, "status")
            self.assertEqual(result["state"], "stopped")


class SystemdModeTests(unittest.TestCase):
    def setUp(self):
        self.root = sandbox(self)
        self._script, self.pid_file = fake_daemon(self.root)
        stub_dir = self.root / "bin"
        stub_dir.mkdir()
        self.log = self.root / "systemctl.log"
        stub = stub_dir / "systemctl"
        stub.write_text('#!/bin/sh\necho "$@" >> %s\nexit 0\n' % self.log)
        stub.chmod(0o755)
        # APPIMAGE "" is falsy for child_mode_default(); the stub systemctl stands in for the real one.
        patcher = patch.dict(os.environ, {"PATH": str(stub_dir) + os.pathsep + os.environ["PATH"],
                                          "ARENA_CHILD_CMD": str(self._script), "APPIMAGE": ""})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mod = load_helper()

    def test_start_goes_to_systemctl_not_a_child(self):
        result = call_service(self.mod, self.root, "start")
        self.assertTrue(result["ok"] and result["success"])
        self.assertIn("--user start arena-7-lighting.service", self.log.read_text())
        self.assertFalse(self.pid_file.exists(), "a child was spawned in systemd mode")
        self.assertEqual(call_service(self.mod, self.root, "status")["state"], "running")


class CliTests(unittest.TestCase):
    def test_main_exit_zero_child_mode(self):
        root = sandbox(self)
        script, _pid_file = fake_daemon(root)
        req, res = root / "req.json", root / "res.json"
        req.write_text(json.dumps({"action": "status"}))
        env = dict(os.environ)
        env.update({"APPIMAGE": "/tmp/arena-test.AppImage", "ARENA_CHILD_CMD": str(script)})
        proc = subprocess.run([sys.executable, str(HELPER),
                               "service", "--request", str(req), "--response", str(res)],
                              capture_output=True, text=True, env=env, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(res.read_text())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["state"], "stopped")


if __name__ == "__main__":
    unittest.main()
