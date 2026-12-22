#!/usr/bin/env python3
"""Backend helper for the Arena 7 Lighting Noctalia plugin (stdlib only).

Invoked as:  python3 arena_helper.py <command> --request <req.json> --response <res.json>
Reads the JSON request file, does the work, writes the JSON response file
and prints a small status JSON ({"ok": true, ...}) to stdout. Exit 0 on
success, 1 on a handled error (the response file still gets an {"ok": false}
payload so the Luau side never reads a stale/missing file).

The plugin is a control surface only: the daemon (ambient.py, managed by
systemctl --user) renders. This helper never opens /dev; `dry_run: true` in a
request is accepted and echoed for contract completeness.

Core reuse: the arena-7-lighting/ Python core is found by walking up from this
file (fallback: env ARENA_CORE_DIR), added to sys.path, and imported lazily —
ambient.py pulls in the sampler, so nothing beyond stdlib may be imported at
module top. Config helpers (load_config/sanitize_v2/migration) come from
ambient.py; the device probe from arena_rgb.py.

Service control: with $APPIMAGE set (AppImage has no systemd unit) or when
the systemctl binary is missing, ambient.py is spawned/terminated as a CHILD
process of the host (module-level handle, ported from gui.py's child mode)
and status watches that child; ARENA_CHILD_CMD (shlex-split) overrides the
child command for probes. Otherwise `systemctl --user`, unchanged.

Paths (env-overridable so tests can point at temp dirs):
  ARENA_CONFIG_PATH  default ~/.config/arena-7-lighting/config.json
  ARENA_PRESETS_PATH default presets.json next to the config file (same
                     location gui.py uses: dirname(CONFIG_PATH)/presets.json)
"""

import argparse
import copy
import json
import os
import shlex
import shutil
import subprocess
import sys
import traceback

SERVICE = "arena-7-lighting.service"
CORE_MARKER = "ambient.py"
QUICK_STYLES = ("ambient", "cycle", "off")
# Global ranges, identical to ambient.sanitize_v2 clamps.
GLOBAL_RANGES = {"brightness": (0, 100), "fps": (1, 30), "smoothness": (0, 100)}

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
    """(ambient, arena_rgb) modules, imported once. Walk-up first, then
    ARENA_CORE_DIR; lazy so the module top stays stdlib-only."""
    global _ambient, _arena_rgb
    if _ambient is not None and _arena_rgb is not None:
        return _ambient, _arena_rgb
    core_dir = _walk_up_core_dir() or os.environ.get("ARENA_CORE_DIR")
    if not core_dir or not os.path.isfile(os.path.join(core_dir, CORE_MARKER)):
        raise HelperError("arena core not found (walk-up failed; set "
                          "ARENA_CORE_DIR to the arena-7-lighting dir)")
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
    # Same location as gui.py PRESETS_PATH: presets.json beside config.json.
    return os.path.join(os.path.dirname(config_path()), "presets.json")


# -- config / presets I/O --------------------------------------------------------

def read_config():
    """Sanitized v2 config via ambient.load_config: identical v1->v2
    migration (config.json.v1.bak, never overwritten) as daemon and GUI."""
    ambient, _ = load_core()
    cfg, _mtime = ambient.load_config(config_path())
    return cfg


def write_config(cfg):
    """Atomic full-file write (tmp + rename), same as gui.py._write_config."""
    path = config_path()
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(cfg, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def read_presets():
    try:
        with open(presets_path()) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_presets(presets):
    path = presets_path()
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(presets, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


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


# -- child mode (AppImage / no systemd) ------------------------------------------

def child_mode_default():
    """True when the daemon runs as a child process, not via systemd:
    inside an AppImage $APPIMAGE is set; systemd is unavailable when the
    systemctl binary is missing. Mirrors gui.py.child_mode_default."""
    return bool(os.environ.get("APPIMAGE")) or shutil.which("systemctl") is None


def child_argv():
    """argv for the child ambient.py. ARENA_CHILD_CMD (shlex-split)
    overrides — probes point it at a harmless stand-in."""
    override = os.environ.get("ARENA_CHILD_CMD")
    if override:
        return shlex.split(override)
    ambient, _ = load_core()
    return [sys.executable, ambient.__file__, "--config", config_path()]


def start_child():
    """Spawn ambient.py as a child process; return (ok, message)."""
    global _child_proc
    if _child_proc is not None and _child_proc.poll() is None:
        return True, ""
    try:
        _child_proc = subprocess.Popen(
            child_argv(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return False, str(exc)
    return True, ""


def stop_child():
    """Terminate the child ambient.py; return (ok, message)."""
    global _child_proc
    proc = _child_proc
    _child_proc = None
    if proc is None or proc.poll() is not None:
        return True, ""
    try:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
    except OSError as exc:
        return False, str(exc)
    return True, ""


def child_running():
    return _child_proc is not None and _child_proc.poll() is None


def service_status():
    """is-active mapped like gui.py._poll_status: 0 running, 3 stopped.
    In child mode the spawned child is watched instead."""
    if child_mode_default():
        return {"state": "running" if child_running() else "stopped"}
    rc, msg = run_service_command(systemctl_cmd("is-active", SERVICE))
    if rc is None:
        return {"state": "unknown", "error": msg}
    return {"state": {0: "running", 3: "stopped"}.get(rc, "unknown"),
            "exit_code": rc}


def device_info():
    _, arena_rgb = load_core()
    path, name = arena_rgb.find_hidraw()
    return {"present": path is not None, "path": path, "name": name}


# -- commands ---------------------------------------------------------------------

def cmd_state(req):
    return {"config": read_config(), "service": service_status(),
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
    return {"config": cfg, "zone": zone}


def cmd_set_global(req):
    cfg = read_config()
    g = cfg["global"]
    for key, (lo, hi) in GLOBAL_RANGES.items():
        if key in req:
            g[key] = load_core()[0]._clamp_int(req[key], lo, hi, g[key])
    if "autostart" in req:
        g["autostart"] = bool(req["autostart"])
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
    write_config(cfg)
    return {"config": cfg}


def cmd_service(req):
    action = req.get("action")
    if action == "status":
        return {"action": action, **service_status()}
    if action not in ("start", "stop"):
        raise HelperError("action must be status, start or stop")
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


COMMANDS = {
    "state": cmd_state,
    "set-zone": cmd_set_zone,
    "set-global": cmd_set_global,
    "quick-all": cmd_quick_all,
    "preset-list": cmd_preset_list,
    "preset-save": cmd_preset_save,
    "preset-delete": cmd_preset_delete,
    "preset-apply": cmd_preset_apply,
    "service": cmd_service,
    "probe": cmd_probe,
}


def _write_response(path, payload):
    """Atomic response write (tmp + rename), same shape as main()'s: the Luau side reads the file,
    stdout only carries the small status."""
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def run(argv):
    """Run one command and return what the caller reads from stdout (the standalone host calls this
    in-process). Same contract as main(): the --response file is ALWAYS written ({"ok": ...} even on
    error) and the returned string is the small status JSON. Purely additive: main() is unchanged."""
    command = argv[0] if argv else None
    options = {"--request": None, "--response": None}
    rest = list(argv[1:])
    try:
        while rest:
            flag = rest.pop(0)
            if flag not in options or not rest:
                raise HelperError("unknown or incomplete option: %s" % flag)
            options[flag] = rest.pop(0)
        if command not in COMMANDS:
            raise HelperError("missing or unknown command (one of: %s)" % ", ".join(sorted(COMMANDS)))
        req = {}
        if options["--request"]:
            with open(options["--request"]) as fh:
                text = fh.read().strip()
            req = json.loads(text) if text else {}
            if req == []:  # an empty Lua table encodes as a JSON array
                req = {}
            if not isinstance(req, dict):
                raise HelperError("the request must be a JSON object")
        payload = COMMANDS[command](req)
        payload = {"ok": True, "command": command, **payload}
    except HelperError as exc:
        payload = {"ok": False, "error": str(exc)}
    except Exception as exc:  # a bug: still answer, so the panel and the app never wait forever
        traceback.print_exc(file=sys.stderr)
        payload = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    try:
        if options["--response"]:
            _write_response(options["--response"], payload)
    except OSError as exc:
        return json.dumps({"ok": False, "error": "cannot write response: %s" % exc})
    return json.dumps({"ok": payload.get("ok", False), "command": payload.get("command", command)})


def main(argv):
    parser = argparse.ArgumentParser(description="Arena 7 Lighting plugin helper")
    parser.add_argument("command", nargs="?", choices=sorted(COMMANDS))
    parser.add_argument("--request", help="JSON request file")
    parser.add_argument("--response", required=True, help="JSON response file")
    args = parser.parse_args(argv)

    req = {}
    if args.request:
        try:
            with open(args.request) as fh:
                text = fh.read().strip()
            req = json.loads(text) if text else {}
        except (OSError, ValueError) as exc:
            req = None
            err = "unreadable request: %s" % exc
    if req is None:
        payload = {"ok": False, "error": err}
    elif args.command is None:
        payload = {"ok": False, "error": "missing command (one of: %s)"
                   % ", ".join(sorted(COMMANDS))}
    else:
        try:
            payload = COMMANDS[args.command](req)
            payload = {"ok": True, "command": args.command, **payload}
        except HelperError as exc:
            payload = {"ok": False, "error": str(exc)}
        except Exception as exc:  # pragma: no cover - safety net for the host
            payload = {"ok": False, "error": "%s: %s"
                       % (type(exc).__name__, exc)}

    try:
        directory = os.path.dirname(os.path.abspath(args.response))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        tmp = args.response + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, args.response)
    except OSError as exc:
        print(json.dumps({"ok": False, "error": "cannot write response: %s" % exc}))
        return 1
    print(json.dumps({"ok": payload.get("ok", False),
                      "command": payload.get("command", args.command)}))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))