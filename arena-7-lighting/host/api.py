# Vendored from Umbriel-Settings (MIT), adapted for Arena 7 Lighting.
"""The `noctalia` and `panel` globals for the shared UI, implemented for the standalone app.

Only the functions the shared Luau code calls are provided. `runAsync` only runs the helper
(arena_helper.py), in-process on a worker thread instead of as a subprocess.
"""

import contextlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
import traceback

from paths import shared_ui_dir

# Helper commands that shell out to systemctl (up to 5 s): the scheduler's slow pool, so they never
# hold the threads that saves and file reads need. File reads (`readFileAsync`, every helper reply)
# have an "io" pool of their own, so they never queue behind a command.
SLOW_HELPER_COMMANDS = {"service"}


def atomic_write(path, data, mode=0o600, sync=True):
    """Replace `path` with `data` (str) so readers never see a partial file: a unique temp file in the
    same directory, then a rename. `sync=False` skips the fsync (throwaway files such as helper
    requests, where only atomicity matters)."""
    path = os.fspath(path)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, mode=0o700, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    handle, tmp = tempfile.mkstemp(dir=directory, prefix=f".{os.path.basename(path)}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            if sync:
                os.fsync(out.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class NoctaliaApi:
    def __init__(self, host, scheduler, data_dir, on_close=None, on_frame_tick=None):
        self.host = host
        self.scheduler = scheduler
        self.data_dir = data_dir
        self.on_close = on_close or (lambda: None)
        self.on_frame_tick = on_frame_tick or (lambda wanted: None)
        self._helpers = {}
        self._helper_lock = threading.Lock()

    # ------------------------------------------------------------------ globals
    def globals(self):
        lua = self.host
        noctalia = lua.to_lua({})
        for name in ("pluginDir", "pluginDataDir", "mkdirAll", "writeFile", "readFile", "readFileAsync",
                     "fileExists", "removeFile", "runAsync", "nowMs"):
            noctalia[name] = getattr(self, name)
        noctalia["json"] = lua.to_lua({})
        noctalia["json"]["encode"] = self.json_encode
        noctalia["json"]["decode"] = self.json_decode
        noctalia["string"] = lua.to_lua({})
        noctalia["string"]["trim"] = lambda value: (value or "").strip()
        panel = lua.to_lua({})
        panel["render"] = lua.render
        panel["close"] = lambda: self.on_close()
        panel["setNeedsFrameTick"] = lambda wanted: self.on_frame_tick(bool(wanted))
        return {"noctalia": noctalia, "panel": panel}

    # ------------------------------------------------------------------ files
    def pluginDir(self):
        return self.host.ui_dir

    def pluginDataDir(self):
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        return self.data_dir

    def mkdirAll(self, path):
        try:
            os.makedirs(os.path.expanduser(path), exist_ok=True)
            return True
        except OSError as error:
            return False, str(error)

    def writeFile(self, path, content):
        path = os.path.expanduser(path)
        try:
            # Atomic (a crash never leaves half a draft). Helper request files (`run/`) are thrown
            # away after one call: no fsync, which could stall the window on a busy disk.
            throwaway = os.path.basename(os.path.dirname(path)) == "run"
            atomic_write(path, content, sync=not throwaway)
            return True
        except OSError as error:
            return False, str(error)

    def readFile(self, path):
        try:
            with open(os.path.expanduser(path), encoding="utf-8") as handle:
                return handle.read()
        except (OSError, UnicodeError) as error:
            return None, str(error)

    def readFileAsync(self, path, callback):
        def work():
            return self.readFile(path)

        def done(result):
            if isinstance(result, tuple):
                self.host.guard(callback, None, result[1])
            else:
                self.host.guard(callback, result, None)
        self.scheduler.background(work, done, lambda error: (None, f"{type(error).__name__}: {error}"), lane="io")
        return True

    def fileExists(self, path):
        return os.path.exists(os.path.expanduser(path))

    def removeFile(self, path):
        try:
            os.remove(os.path.expanduser(path))
            return True
        except OSError as error:
            return False, str(error)

    # ------------------------------------------------------------------ processes
    def _helper(self, path):
        """Import arena_helper.py once and reuse it (its commands then run in this process)."""
        path = os.path.abspath(path)
        with self._helper_lock:  # the first calls arrive together on worker threads; import once, undisturbed
            if path not in self._helpers:
                spec = importlib.util.spec_from_file_location("arena_helper", path)
                module = importlib.util.module_from_spec(spec)
                # The helper module is restored to its original sys.path afterwards, so a module name it
                # adds can never shadow one of this app's own for later imports.
                saved_path = list(sys.path)
                try:
                    spec.loader.exec_module(module)
                finally:
                    sys.path[:] = saved_path
                self._helpers[path] = module
            return self._helpers[path]

    def runAsync(self, argv, callback=None, timeout=None):
        is_list = self.host.is_table(argv)  # here, not in the worker thread: it would wait for the Lua lock
        args = [str(argv[i]) for i in range(1, len(argv) + 1)] if is_list else [str(argv)]
        command = args[3] if len(args) > 3 else ""
        lane = "slow" if command in SLOW_HELPER_COMMANDS else "fast"

        def work():
            if len(args) < 3 or os.path.basename(args[2]) != "arena_helper.py":
                return {"exitCode": 127, "stdout": "", "stderr": "The app only runs arena_helper.py.",
                        "timedOut": False}
            # The callback must always run: an exception here would leave the UI waiting for the helper.
            try:
                helper_path = os.path.join(shared_ui_dir(), "arena_helper.py")
                return {"exitCode": 0, "stdout": self._helper(helper_path).run(args[3:]), "stderr": "",
                        "timedOut": False}
            except Exception:  # an import error or a helper bug; reported like a crashed process
                return {"exitCode": 1, "stdout": "", "stderr": traceback.format_exc(), "timedOut": False}

        def done(result):
            if callback is not None:
                result.update(stdoutTruncated=False, stderrTruncated=False)
                self.host.guard(callback, self.host.to_lua(result))
        self.scheduler.background(work, done, lambda error: {
            "exitCode": 1, "stdout": "", "stderr": "".join(traceback.format_exception(error)), "timedOut": False},
            lane=lane)
        return True

    # ------------------------------------------------------------------ misc
    def json_encode(self, value, pretty=False):
        try:
            return json.dumps(self.host.to_py(value), ensure_ascii=False, indent=2 if pretty else None)
        except (TypeError, ValueError) as error:
            return None, str(error)

    def json_decode(self, text):
        try:
            return self.host.to_lua(json.loads(text))
        except (TypeError, ValueError) as error:
            return None, str(error)

    def nowMs(self):
        return int(time.time() * 1000)
