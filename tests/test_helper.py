"""Helper run() test: the standalone host calls arena_helper.run(argv) in-process; it must
return the small status JSON and always write the --response file (the file contract
lib/helper.luau reads). Sandboxed config; child-mode env keeps real systemd out of it.
"""

import json
import os
import unittest
from unittest.mock import patch

from host_support import fake_daemon, load_helper, sandbox


class HelperRunTests(unittest.TestCase):
    def setUp(self):
        self.root = sandbox(self)
        script, _pid = fake_daemon(self.root)
        patcher = patch.dict(os.environ, {"APPIMAGE": "/tmp/arena-test.AppImage",
                                          "ARENA_CHILD_CMD": str(script)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mod = load_helper()

    def call(self, command, req=None):
        req_path = self.root / "req.json"
        res_path = self.root / "res.json"
        req_path.write_text(json.dumps(req if req is not None else {}))
        out = self.mod.run([command, "--request", str(req_path), "--response", str(res_path)])
        return json.loads(out), json.loads(res_path.read_text())

    def test_state_returns_config_and_writes_response(self):
        status, payload = self.call("state")
        self.assertTrue(status["ok"])
        self.assertEqual(status["command"], "state")
        self.assertTrue(payload["ok"])
        config = payload["config"]
        self.assertIsInstance(config, dict)
        self.assertTrue(config, "state must carry the (default) v2 config")
        self.assertEqual(payload["service"]["state"], "stopped")  # child mode, nothing spawned
        self.assertIn("device", payload)
        self.assertTrue((self.root / "config.json").exists(), "load_config creates the default file")

    def test_error_still_writes_response_file(self):
        status, payload = self.call("not-a-command")
        self.assertFalse(status["ok"])
        self.assertFalse(payload["ok"])
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
