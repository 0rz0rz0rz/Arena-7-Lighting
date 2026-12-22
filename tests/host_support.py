"""Shared fixtures for the app tests: sandboxed XDG/config dirs and a fake child daemon.

Mirrors Umbriel-Settings' tests/host_support.py: everything a test touches lives in a
temporary dir undone by the test's cleanups, so the real daemon, config and presets are
never read or written.
"""

import importlib.util
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

try:
    import lupa  # noqa: F401
except ImportError:  # pragma: no cover - lupa is a runtime dependency of the app
    lupa = None

ROOT = Path(__file__).resolve().parents[1]
HOST_DIR = ROOT / "arena-7-lighting" / "host"
PLUGIN_DIR = ROOT / "noctalia-plugin" / "arena-7-lighting"
HELPER = PLUGIN_DIR / "arena_helper.py"


def sandbox(test):
    """Temp root with empty XDG dirs and ARENA_CONFIG_PATH inside it (isolated_home style:
    the patches are undone by the test's cleanups). Takes a test instance or a test class.
    Returns the root Path."""
    temp = tempfile.TemporaryDirectory(prefix="arena-test-")
    add = test.addClassCleanup if isinstance(test, type) else test.addCleanup
    add(temp.cleanup)
    root = Path(temp.name)
    env = patch.dict(os.environ, {
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_STATE_HOME": str(root / "state"),
        "ARENA_CONFIG_PATH": str(root / "config.json"),
    })
    env.start()
    add(env.stop)
    return root


def load_helper():
    """A fresh arena_helper module (module-level state like _child_proc must not leak
    between tests; the hyphen in the path blocks a package import)."""
    spec = importlib.util.spec_from_file_location("arena_helper_under_test", HELPER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_daemon(root, pid_name="child.pid"):
    """A stand-in daemon: writes its pid to root/pid_name, then sleeps. Child-mode tests
    point ARENA_CHILD_CMD at it; stop must terminate it."""
    script = root / "fake_daemon.sh"
    pid_file = root / pid_name
    script.write_text("#!/bin/sh\necho $$ > %s\nexec sleep 30\n" % pid_file)
    script.chmod(0o755)
    return script, pid_file


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def wait_for_pid(pid_file, timeout=2.0):
    """The fake daemon writes its pid just after exec: poll until it appears."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pid_file.exists():
            return int(pid_file.read_text().strip())
        time.sleep(0.04)
    return None
