#!/usr/bin/env python3
"""Backend helper for the Arena 7 Lighting Noctalia plugin (stdlib only).

Invoked as:  python3 arena_helper.py <command> --request <req.json> --response <res.json>
Reads the JSON request file, does the work, writes the JSON response file
and prints a small status JSON ({"ok": true, ...}) to stdout. Exit 0 on
success, 1 on a handled error (the response file still gets an {"ok": false}
payload so the Luau side never reads a stale/missing file).

The plugin is a control surface only: the daemon (ambient.py) renders. This
helper never opens /dev; `dry_run: true` in a request is accepted and echoed
for contract completeness.

Core reuse: the daemon's modules are in arena_core/ beside this file (a copy
made by tools/sync_plugin_core.py, so the installed plugin is complete). In the
AppImage they are found by walking up from this file, else in $ARENA_CORE_DIR.
They are imported lazily: nothing beyond stdlib may be imported at module top.

Who runs the daemon (child_mode_default):
  systemd  the user installed arena-7-lighting.service: `systemctl --user`.
  child    everybody else, and always in the AppImage. The app spawns
           ambient.py itself (start_child). In Noctalia service.luau runs
           `arena_helper.py daemon` as a stream: Noctalia ends it with the
           plugin, and the daemon ends itself when Noctalia is gone. "service
           started" waits until it is up.
In child mode the pid is kept in daemon.pid beside the config, so every panel
and a reopened app find the daemon (the app's lights stay on after its window
closes). ARENA_CHILD_CMD (shlex-split) replaces the daemon command in tests.

Paths (env-overridable so tests can point at temp dirs):
  ARENA_CONFIG_PATH  default ~/.config/arena-7-lighting/config.json
  ARENA_PRESETS_PATH default presets.json next to the config file
colors.json (recent and favorite colors of the picker) is next to the config too.
"""

import argparse
import contextlib
import copy
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import traceback

SERVICE = "arena-7-lighting.service"
CORE_MARKER = "ambient.py"
BUNDLED_CORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arena_core")
QUICK_STYLES = ("ambient", "cycle", "off")
# A child daemon that cannot use the speakers exits right away; wait this long
# for that before reporting a successful start.
CHILD_START_GRACE_S = 0.7
STARTED_TIMEOUT_S = 8.0  # for Noctalia to run service.luau's stream
CHILD_EXIT_REASONS = {1: "the Arena 7 was not found; check its USB cable",
                      2: "no permission to use the Arena 7; install the udev rule (see README)"}
# Global ranges, identical to ambient.sanitize_v2 clamps.
GLOBAL_RANGES = {"brightness": (0, 100), "fps": (1, 30), "smoothness": (0, 100),
                 "vividness": (0, 100)}

# Together these fill the 16 swatches Noctalia's color picker takes.
MAX_FAVORITES = 8
MAX_RECENT = 8
HEX_COLOR = re.compile("#[0-9A-F]{6}")

_ambient = None
_arena_rgb = None
# Child daemon handle: module level so it survives across in-process run()
# calls (the standalone host's runAsync reuses the cached import).
_child_proc = None


class HelperError(Exception):
    """Handled failure: becomes {"ok": false, "error": ...}."""


# -- core resolution -----------------------------------------------------------

def _walk_up_core_dir():
    """First ancestor of this file containing arena-7-lighting/ambient.py."""
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        nested = os.path.join(d, "arena-7-lighting", CORE_MARKER)
        if os.path.isfile(nested):
            return os.path.join(d, "arena-7-lighting")
        if (os.path.isfile(os.path.join(d, CORE_MARKER))
                and os.path.basename(d) == "arena-7-lighting"):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def load_core():
    """(ambient, arena_rgb) modules, imported once; lazy so the module top
    stays stdlib-only."""
    global _ambient, _arena_rgb
    if _ambient is not None and _arena_rgb is not None:
        return _ambient, _arena_rgb
    core_dir = BUNDLED_CORE
    if not os.path.isfile(os.path.join(core_dir, CORE_MARKER)):
        core_dir = _walk_up_core_dir() or os.environ.get("ARENA_CORE_DIR")
    if not core_dir or not os.path.isfile(os.path.join(core_dir, CORE_MARKER)):
        raise HelperError("arena_core/ is missing beside arena_helper.py; "
                          "reinstall the plugin")
    if core_dir not in sys.path:
        sys.path.insert(0, core_dir)
    import ambient
    import arena_rgb
    _ambient, _arena_rgb = ambient, arena_rgb
    return _ambient, _arena_rgb


# -- paths -----------------------------------------------------------------------

def config_path():
    return os.environ.get("ARENA_CONFIG_PATH") or load_core()[0].CONFIG_PATH


def presets_path():
    override = os.environ.get("ARENA_PRESETS_PATH")
    if override:
        return override
    return os.path.join(os.path.dirname(config_path()), "presets.json")


# -- config / presets I/O --------------------------------------------------------

@contextlib.contextmanager
def store_lock():
    """Held across read-change-write of the config and presets: the plugin
    runs one helper process per change and the app several threads, so two
    quick changes would otherwise overwrite each other. Not reentrant."""
    directory = os.path.dirname(os.path.abspath(config_path()))
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, ".lock"), "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield


def _write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    load_core()[0].write_json(path, data)


def read_config():
    """Sanitized v2 config via ambient.load_config: identical v1->v2
    migration (config.json.v1.bak, never overwritten) as daemon and GUI."""
    ambient, _ = load_core()
    keep_damaged_config()
    cfg, _mtime = ambient.load_config(config_path())
    return cfg


def config_problem():
    """Why config.json is no valid JSON, or None (also when it is missing)."""
    try:
        with open(config_path()) as fh:
            json.load(fh)
    except ValueError as exc:
        return str(exc)
    except OSError:
        pass  # missing: created by load_config
    return None


def keep_damaged_config():
    """The next change replaces an unreadable config.json with defaults plus
    that change: copy it first. Returns a warning for the user, or None."""
    problem = config_problem()
    if problem is None:
        return None
    path = config_path()
    shutil.copyfile(path, path + ".damaged")
    return ("config.json is damaged (%s). These are the default settings; "
            "your file was copied to %s." % (problem, path + ".damaged"))


def write_config(cfg):
    _write_json(config_path(), cfg)


def read_presets():
    """{name: config}. A damaged file is an error, not "no presets": the next
    save would replace every preset the user has."""
    try:
        with open(presets_path()) as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise HelperError("cannot read %s: %s" % (presets_path(), exc))
    if not isinstance(data, dict):
        raise HelperError("%s does not hold presets" % presets_path())
    return data


def write_presets(presets):
    _write_json(presets_path(), presets)


def read_colors():
    """{"favorites": [...], "recent": [...]}, "#RRGGBB" each. A damaged file is
    copied aside: it must not stand in the way of changing a color."""
    path = os.path.join(os.path.dirname(os.path.abspath(config_path())), "colors.json")
    data = {}
    try:
        with open(path) as fh:
            data = json.load(fh)
    except ValueError:
        shutil.copyfile(path, path + ".damaged")
    except OSError:
        pass  # none yet
    if not isinstance(data, dict):
        data = {}
    colors = {}
    for key, limit in (("favorites", MAX_FAVORITES), ("recent", MAX_RECENT)):
        values = data.get(key)
        colors[key] = [c for c in (values if isinstance(values, list) else [])
                       if isinstance(c, str) and HEX_COLOR.fullmatch(c)][:limit]
    return colors


def write_colors(colors):
    _write_json(os.path.join(os.path.dirname(os.path.abspath(config_path())), "colors.json"), colors)


# -- service / device -------------------------------------------------------------

def systemctl_cmd(*args):
    return ["systemctl", "--user"] + list(args)


def run_service_command(cmd, timeout=5):
    """Run a service command; (returncode, message) or (None, exc) if it
    could not run at all. Module-level so tests can swap in a fake."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)
    return proc.returncode, (proc.stderr.strip() or proc.stdout.strip())


# -- child mode (no systemd unit) -------------------------------------------------

def unit_installed():
    """Whether the user set up arena-7-lighting.service (README of the app)."""
    home = os.path.expanduser("~")
    folders = (os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"),
               os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share"),
               "/etc", "/usr/local/lib", "/usr/lib")
    return any(os.path.lexists(os.path.join(d, "systemd/user", SERVICE)) for d in folders)


def child_mode_default():
    """True when the daemon is not run by systemd: always inside an AppImage,
    else without the unit or without systemctl."""
    return (bool(os.environ.get("APPIMAGE")) or not unit_installed()
            or shutil.which("systemctl") is None)


def child_argv():
    """argv for the child ambient.py. ARENA_CHILD_CMD (shlex-split)
    overrides — probes point it at a harmless stand-in."""
    override = os.environ.get("ARENA_CHILD_CMD")
    if override:
        return shlex.split(override)
    ambient, _ = load_core()
    return [sys.executable, ambient.__file__, "--config", config_path()]


def _pid_file():
    return os.path.join(os.path.dirname(os.path.abspath(config_path())), "daemon.pid")


def _start_ticks(pid):
    """Kernel start time of a live process, or None (gone or a zombie).
    Together with the pid it identifies a process across pid reuse."""
    try:
        with open("/proc/%d/stat" % pid) as fh:
            fields = fh.read().rpartition(")")[2].split()
    except (OSError, ValueError):
        return None
    return None if fields[0] in "ZX" else fields[19]


def _adopted_pid():
    """Pid of a daemon that an earlier app window started, or None."""
    try:
        with open(_pid_file()) as fh:
            pid, ticks = fh.read().split()
        pid = int(pid)
    except (OSError, ValueError):
        return None
    return pid if _start_ticks(pid) == ticks else None


def start_child():
    """Spawn ambient.py as a child process; return (ok, message)."""
    global _child_proc
    if child_running():
        return True, ""
    try:
        proc = subprocess.Popen(
            child_argv(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return False, str(exc)
    try:
        code = proc.wait(timeout=CHILD_START_GRACE_S)
        return False, CHILD_EXIT_REASONS.get(code, "it exited with status %s" % code)
    except subprocess.TimeoutExpired:
        pass
    _child_proc = proc
    _save_pid(proc.pid)
    return True, ""


def _save_pid(pid):
    try:
        with open(_pid_file(), "w") as fh:
            fh.write("%d %s\n" % (pid, _start_ticks(pid)))
    except OSError as exc:
        print("daemon pid not saved: %s" % exc, file=sys.stderr)


def run_daemon():
    """Become the daemon (service.luau's stream). A daemon that already runs is
    replaced: after a script reload it is one that Noctalia is just ending."""
    parent = os.getppid()  # Noctalia; it does not end its streams when it quits
    with store_lock():
        ok, message = stop_child()
        if not ok:
            print("could not stop the running daemon: %s" % message, file=sys.stderr)
            return 1
        _save_pid(os.getpid())  # stays the same through exec
    if sys.pycache_prefix:
        os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix
    argv = child_argv()
    if not os.environ.get("ARENA_CHILD_CMD"):
        argv += ["--parent", str(parent)]
    os.execvp(argv[0], argv)


def wait_started():
    """(ok, message) once the daemon that service.luau starts is up."""
    deadline = time.monotonic() + STARTED_TIMEOUT_S
    while time.monotonic() < deadline:
        pid = _adopted_pid()
        if pid is not None:
            time.sleep(CHILD_START_GRACE_S)
            if _adopted_pid() == pid:
                return True, ""
        time.sleep(0.05)
    return False, "the reason is in Noctalia's log, ~/.cache/noctalia/noctalia.log"


def _wait_gone(pid, ticks, timeout):
    deadline = time.monotonic() + timeout
    while _start_ticks(pid) == ticks:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def stop_child():
    """Terminate the child ambient.py; return (ok, message)."""
    global _child_proc
    proc, _child_proc = _child_proc, None
    try:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        else:
            pid = _adopted_pid()
            if pid is not None:
                ticks = _start_ticks(pid)
                os.kill(pid, signal.SIGTERM)
                if not _wait_gone(pid, ticks, 2):
                    os.kill(pid, signal.SIGKILL)
                    _wait_gone(pid, ticks, 2)
    except ProcessLookupError:
        pass  # it ended by itself in between
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    with contextlib.suppress(OSError):
        os.unlink(_pid_file())
    return True, ""


def child_running():
    if _child_proc is not None and _child_proc.poll() is None:
        return True
    return _adopted_pid() is not None


def service_status():
    """is-active exit codes: 0 running, 3 stopped.
    In child mode the spawned child is watched instead."""
    if child_mode_default():
        return {"state": "running" if child_running() else "stopped"}
    rc, msg = run_service_command(systemctl_cmd("is-active", SERVICE))
    if rc is None:
        return {"state": "unknown", "error": msg}
    return {"state": {0: "running", 3: "stopped"}.get(rc, "unknown"),
            "exit_code": rc}


def autostart_enabled():
    """What systemd will really do at login; None when it cannot say (no unit
    installed, no systemd) or in child mode, where nothing starts at login."""
    if child_mode_default():
        return None
    rc, msg = run_service_command(systemctl_cmd("is-enabled", SERVICE))
    if rc == 0:
        return True
    return False if msg.strip() == "disabled" else None


def device_info():
    _, arena_rgb = load_core()
    path, name = arena_rgb.find_hidraw()
    return {"present": path is not None, "path": path, "name": name,
            "writable": path is not None and os.access(path, os.W_OK)}


# -- commands ---------------------------------------------------------------------

def cmd_state(req):
    with store_lock():  # reading may create or migrate the file
        warning = keep_damaged_config()
        cfg = read_config()
    # The real login state sits beside the config, whose flag can be out of date
    # (systemctl enable/disable run in a terminal).
        colors = read_colors()
    return {"config": cfg, "warning": warning, "colors": colors,
            "config_path": config_path(),
            "live": load_core()[0].runtime_path(config_path(), "live"),
            "service": {**service_status(), "autostart": autostart_enabled(),
                        "mode": "child" if child_mode_default() else "systemd"},
            "device": device_info()}


def cmd_set_zone(req):
    ambient, _ = load_core()
    zone = req.get("zone")
    if isinstance(zone, bool) or not isinstance(zone, int) or not 0 <= zone <= 3:
        raise HelperError("zone must be an integer 0..3")
    cfg = read_config()
    z = cfg["zones"][zone]
    if "style" in req:
        if req["style"] not in ambient.VALID_MODES:
            raise HelperError("style must be one of %s"
                              % ", ".join(ambient.VALID_MODES))
        z["style"] = req["style"]
    if "color" in req:
        # Sanitize rules: clamp each channel 0..255; fall back to the zone's
        # current color when the value is unusable.
        z["color"] = ambient._clamp_color(req["color"], z["color"])
    if "hue_offset" in req:
        z["hue_offset"] = ambient._clamp_int(req["hue_offset"], 0, 359,
                                             z["hue_offset"])
    write_config(cfg)
    colors = read_colors()
    if "color" in req:
        used = "#%02X%02X%02X" % tuple(z["color"])
        colors["recent"] = ([used] + [c for c in colors["recent"] if c != used])[:MAX_RECENT]
        write_colors(colors)
    return {"config": cfg, "zone": zone, "colors": colors}


def cmd_favorite_color(req):
    color = str(req.get("color") or "").upper()
    if not HEX_COLOR.fullmatch(color):
        raise HelperError("color must look like #RRGGBB")
    colors = read_colors()
    others = [c for c in colors["favorites"] if c != color]
    if req.get("on"):
        if len(others) >= MAX_FAVORITES:
            raise HelperError("There is room for %d favorite colors. Remove one first." % MAX_FAVORITES)
        others.append(color)
    colors["favorites"] = others
    write_colors(colors)
    return {"colors": colors}


def cmd_identify(req):
    """Ask the running daemon to blink one zone for a moment."""
    ambient, _ = load_core()
    zone = req.get("zone")
    if isinstance(zone, bool) or not isinstance(zone, int) or not 0 <= zone <= 3:
        raise HelperError("zone must be an integer 0..3")
    path = ambient.runtime_path(config_path(), "identify")
    if path is None or service_status()["state"] != "running":
        raise HelperError("Start the lights first, then a zone can blink.")
    with open(path + ".tmp", "w") as fh:
        fh.write(str(zone))
    os.replace(path + ".tmp", path)
    return {"zone": zone}


def cmd_set_global(req):
    cfg = read_config()
    g = cfg["global"]
    for key, (lo, hi) in GLOBAL_RANGES.items():
        if key in req:
            g[key] = load_core()[0]._clamp_int(req[key], lo, hi, g[key])
    if "autostart" in req:
        wanted = bool(req["autostart"])
        if not child_mode_default():
            action = "enable" if wanted else "disable"
            rc, msg = run_service_command(systemctl_cmd(action, SERVICE))
            if rc != 0:
                raise HelperError("could not %s start on login: %s" % (action, msg or rc))
        g["autostart"] = wanted
    for key in ("fade_on_lock", "lights_on"):
        if key in req:
            g[key] = bool(req[key])
    write_config(cfg)
    return {"config": cfg}


def cmd_quick_all(req):
    style = req.get("style")
    if style not in QUICK_STYLES:
        raise HelperError("style must be one of %s" % ", ".join(QUICK_STYLES))
    cfg = read_config()
    for z in cfg["zones"]:
        z["style"] = style
    write_config(cfg)
    return {"config": cfg}


def _preset_name(req):
    name = req.get("name")
    if not isinstance(name, str) or not name.strip():
        raise HelperError("preset needs a name")
    return name.strip()


def cmd_preset_list(req):
    presets = read_presets()
    return {"presets": presets, "names": sorted(presets)}


def cmd_preset_save(req):
    name = _preset_name(req)
    presets = read_presets()
    presets[name] = copy.deepcopy(read_config())
    write_presets(presets)
    return {"names": sorted(presets)}


def cmd_preset_delete(req):
    name = _preset_name(req)
    presets = read_presets()
    if name not in presets:
        raise HelperError("no preset named %r" % name)
    del presets[name]
    write_presets(presets)
    return {"names": sorted(presets)}


def cmd_preset_apply(req):
    name = _preset_name(req)
    presets = read_presets()
    if name not in presets:
        raise HelperError("no preset named %r" % name)
    cfg = load_core()[0].sanitize_v2(presets[name])
    # A look, not a system setting: it must not change what happens at login
    # or on the lock screen, nor switch the lights on.
    current = read_config()["global"]
    for key in ("autostart", "fade_on_lock", "lights_on"):
        cfg["global"][key] = current[key]
    write_config(cfg)
    return {"config": cfg}


def cmd_service(req):
    action = req.get("action")
    if action == "status":
        # The panel's poll: also carries changes made elsewhere (app, plugin,
        # editor) while it is open.
        with store_lock():
            # An editor may be half way through saving: no config this time.
            cfg = None if config_problem() else read_config()
        return {"action": action, **service_status(), "device": device_info(), "config": cfg}
    if action == "started":
        ok, msg = wait_started()
        return {"action": action, "success": ok, "message": msg, "device": device_info()}
    if action not in ("start", "stop"):
        raise HelperError("action must be status, start, started or stop")
    if child_mode_default():
        ok, msg = start_child() if action == "start" else stop_child()
        if not ok:
            raise HelperError("could not %s the daemon child: %s"
                              % (action, msg))
        return {"action": action, "success": True, "message": msg}
    rc, msg = run_service_command(systemctl_cmd(action, SERVICE))
    if rc is None:
        raise HelperError("could not run %s: %s" % (action, msg))
    # "success", not "ok": main() splats this over the top-level status.
    return {"action": action, "success": rc == 0, "exit_code": rc,
            "message": msg}


def cmd_probe(req):
    return {"device": device_info(), "dry_run": bool(req.get("dry_run", False))}


# These read, change and write the config or presets: run them one at a time.
LOCKED_COMMANDS = {"set-zone", "set-global", "quick-all", "favorite-color", "identify",
                   "preset-save", "preset-delete", "preset-apply"}
COMMANDS = {
    "state": cmd_state,
    "set-zone": cmd_set_zone,
    "set-global": cmd_set_global,
    "quick-all": cmd_quick_all,
    "favorite-color": cmd_favorite_color,
    "identify": cmd_identify,
    "preset-list": cmd_preset_list,
    "preset-save": cmd_preset_save,
    "preset-delete": cmd_preset_delete,
    "preset-apply": cmd_preset_apply,
    "service": cmd_service,
    "probe": cmd_probe,
}


def _write_response(path, payload):
    """Atomic response write: the Luau side reads this file, stdout only
    carries the small status. Stdlib only, so it works without the core."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"  # request and response names are unique per call
    with open(tmp, "w") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def _read_request(path):
    try:
        with open(path) as fh:
            text = fh.read().strip()
        req = json.loads(text) if text else {}
    except (OSError, ValueError) as exc:
        raise HelperError("unreadable request: %s" % exc)
    if req == []:  # an empty Lua table encodes as a JSON array
        return {}
    if not isinstance(req, dict):
        raise HelperError("the request must be a JSON object")
    return req


def execute(command, request_path):
    """Run one command; always returns a payload, never raises."""
    try:
        if command not in COMMANDS:
            raise HelperError("missing or unknown command (one of: %s)"
                              % ", ".join(sorted(COMMANDS)))
        req = _read_request(request_path) if request_path else {}
        with store_lock() if command in LOCKED_COMMANDS else contextlib.nullcontext():
            return {"ok": True, "command": command, **COMMANDS[command](req)}
    except HelperError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:  # a bug: still answer, so the UI never waits forever
        traceback.print_exc(file=sys.stderr)
        return {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}


def _reply(command, payload, response_path):
    """Write the response file; returns the status dict for stdout."""
    try:
        if response_path:
            _write_response(response_path, payload)
    except OSError as exc:
        return {"ok": False, "error": "cannot write response: %s" % exc}
    return {"ok": payload["ok"], "command": command}


def run(argv):
    """In-process entry for the standalone host. Same contract as main(): the
    --response file is always written and the small status JSON returned."""
    command = argv[0] if argv else None
    options = {"--request": None, "--response": None}
    rest = list(argv[1:])
    payload = None
    while rest:
        flag = rest.pop(0)
        if flag not in options or not rest:
            payload = {"ok": False, "error": "unknown or incomplete option: %s" % flag}
            break
        options[flag] = rest.pop(0)
    if payload is None:
        payload = execute(command, options["--request"])
    return json.dumps(_reply(command, payload, options["--response"]))


def main(argv):
    if argv == ["daemon"]:
        return run_daemon()
    parser = argparse.ArgumentParser(description="Arena 7 Lighting plugin helper")
    parser.add_argument("command", nargs="?", choices=sorted(COMMANDS))
    parser.add_argument("--request", help="JSON request file")
    parser.add_argument("--response", required=True, help="JSON response file")
    args = parser.parse_args(argv)
    status = _reply(args.command, execute(args.command, args.request), args.response)
    print(json.dumps(status))
    return 0 if status["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
