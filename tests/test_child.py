"""Child-mode test: with $APPIMAGE set, Start/Stop/status spawn and watch ambient.py as a
child (fake ARENA_CHILD_CMD stand-in); without it, the systemctl path is taken and no child
is spawned. Step 3 check, ported to unittest; the real daemon is never touched.
"""

import json
import os
import subprocess
import sys
import threading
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


    def test_reopened_app_controls_the_daemon_left_running(self):
        with patch.dict(os.environ, {"APPIMAGE": "/tmp/arena-test.AppImage",
                                     "ARENA_CHILD_CMD": str(self.script)}):
            call_service(self.mod, self.root, "start")
            pid = wait_for_pid(self.pid_file)
            first = self.mod._child_proc
            # The next app window is a new process: no handle, only the pid file. Reap the
            # child like init would, or it stays a zombie of this test process.
            reaper = threading.Thread(target=first.wait)
            reaper.start()
            mod = load_helper()
            self.assertEqual(call_service(mod, self.root, "status")["state"], "running")
            call_service(mod, self.root, "start")
            self.assertIsNone(mod._child_proc, "a second daemon was started")
            self.assertTrue(call_service(mod, self.root, "stop")["success"])
            reaper.join(5)
            self.assertFalse(pid_alive(pid))
            self.assertEqual(call_service(mod, self.root, "status")["state"], "stopped")

    def test_stale_pid_file_is_not_trusted(self):
        # Same pid, another start time: a different process that must not be killed.
        (self.root / "daemon.pid").write_text("%d 1\n" % os.getpid())
        with patch.dict(os.environ, {"APPIMAGE": "/tmp/arena-test.AppImage"}):
            self.assertEqual(call_service(self.mod, self.root, "status")["state"], "stopped")
            self.assertTrue(call_service(self.mod, self.root, "stop")["success"])

    def test_daemon_that_exits_at_once_is_reported(self):
        with patch.dict(os.environ, {"APPIMAGE": "/tmp/arena-test.AppImage",
                                     "ARENA_CHILD_CMD": "sh -c 'exit 1'"}):
            result = call_service(self.mod, self.root, "start")
        self.assertFalse(result["ok"])
        self.assertIn("not found", result["error"])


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
        unit = self.root / "config" / "systemd" / "user" / "arena-7-lighting.service"
        unit.parent.mkdir(parents=True)
        unit.touch()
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


class NoctaliaChildModeTests(unittest.TestCase):
    """No systemd unit: service.luau runs `arena_helper.py daemon` as a stream."""

    def setUp(self):
        self.root = sandbox(self)
        script, self.pid_file = fake_daemon(self.root)
        patcher = patch.dict(os.environ, {"ARENA_CHILD_CMD": str(script), "APPIMAGE": ""})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mod = load_helper()

    def stream(self):
        proc = subprocess.Popen([sys.executable, str(HELPER), "daemon"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_started_waits_for_the_stream_and_stop_ends_it(self):
        self.assertTrue(self.mod.child_mode_default())
        proc = self.stream()
        result = call_service(self.mod, self.root, "started")
        self.assertTrue(result["ok"] and result["success"], result)
        self.assertEqual(self.mod._adopted_pid(), proc.pid)
        threading.Thread(target=proc.wait).start()  # Noctalia reaps it
        self.assertTrue(call_service(self.mod, self.root, "stop")["success"])
        self.assertEqual(call_service(self.mod, self.root, "status")["state"], "stopped")

    def test_a_new_stream_replaces_the_old_one(self):
        first = self.stream()
        self.assertTrue(call_service(self.mod, self.root, "started")["success"])
        reaper = threading.Thread(target=first.wait)
        reaper.start()
        second = self.stream()
        reaper.join(10)
        self.assertIsNotNone(first.returncode, "the old daemon still runs")
        self.assertTrue(call_service(self.mod, self.root, "started")["success"])
        self.assertEqual(self.mod._adopted_pid(), second.pid)

    def test_a_stream_that_never_comes_up_is_reported(self):
        self.mod.STARTED_TIMEOUT_S = 0.2
        result = call_service(self.mod, self.root, "started")
        self.assertFalse(result["success"])
        self.assertIn("noctalia.log", result["message"])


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
