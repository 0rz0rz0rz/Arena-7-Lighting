#!/usr/bin/env python3
"""Ambient lighting daemon for the SteelSeries Arena 7.

Loop: capture screen at cfg fps (only when a zone is styled "ambient") ->
per-zone colors at OUTPUT_FPS -> build 64-byte frame -> write hidraw.
Config: JSON at ~/.config/arena-7-lighting/config.json, re-read each loop
when its mtime changes (hot reload). Missing file/dir is created with
defaults. A presets.json in the config dir is ignored by the daemon.

Config schema v2:
  {"version": 2,
   "global": {"brightness": 0-100, "fps": 1-30, "smoothness": 0-100,
              "vividness": 0-100, "autostart": bool, "fade_on_lock": bool,
              "lights_on": bool},
   "zones": [{"style": ambient|static|cycle|breath|off, "color": [r,g,b],
              "hue_offset": 0-359} x 4]}
  Zone order: 0=left-base, 1=left-rear, 2=right-base, 3=right-rear.

v1 configs ({"mode": ..., "zones": [bool x4], ...}, as written by GUI v1)
are migrated on load: the original bytes are copied to <config>.v1.bak
(never overwritten) and the file is rewritten as v2.

sanitize_v2() accepts both versions, fills defaults and clamps every value.

Per-zone styles:
  ambient  outer-left/right 20% strips, per-channel edge-weighted medians ->
           zones 0,1 / 2,3, interpolated between captures at OUTPUT_FPS
           (sampler.py)
  static   constant zone color
  cycle    hue rotates 360 deg over ~10 s, shifted by the zone hue_offset
  breath   zone color scaled by a sine, period ~4 s
  off      zone black, brightness byte 0

Lit zones never emit below MIN_BRIGHTNESS_FRACTION (5%) of full scale: a
black color (black screen, dark video) glows neutral grey at the floor, so the
lights keep a dim neutral glow instead of going fully off. Near-black screens
blend into that grey evenly. Breathing bottoms out at the floor in its own
color.

Screen capture runs on a worker thread: it waits for the screen to change (or
~50 ms for grim), which would stall the output ticks and turn the
interpolation into jumps.

While the screen is locked or the computer goes to sleep (sessionwatch.py) the
lights fade out, unless global fade_on_lock is false. global lights_on false
fades them out too and keeps them out; the zone styles stay as they are.

For the control panels, two small files in $XDG_RUNTIME_DIR (runtime_path):
  .live      the four colors being shown, "#RRGGBB " x4, updated in place
  .identify  written by a panel: the zone to blink for a moment

CLI: ambient.py [--config PATH] [--no-device] [--dry-run] [--seconds N] [--parent PID]
Exit codes follow arena_rgb.py: 0 ok, 1 device not found, 2 permission. With
--parent (the Noctalia plugin) it waits for both instead, and ends when that
process is gone.
"""

import argparse
import concurrent.futures
import json
import math
import os
import select
import shutil
import signal
import sys
import tempfile
import time
import zlib

import arena_rgb
from sampler import Screen
from sessionwatch import SessionWatch

CONFIG_PATH = os.path.expanduser("~/.config/arena-7-lighting/config.json")
VALID_MODES = ("ambient", "static", "cycle", "breath", "off")
CYCLE_PERIOD_S = 10.0
BREATH_PERIOD_S = 4.0
# While the lights are out: how soon a new setting, an unlock or an identify
# request is noticed.
OFF_POLL_S = 0.25
FADE_S = 0.8  # full fade on lock/unlock; a suspend waits for it
LIVE_INTERVAL_S = 0.1
IDENTIFY_S = 1.8
IDENTIFY_BLINK_S = 0.6
# How often to look for the device again after a link loss: the speaker's
# own USB link resets under load and re-enumerates a few seconds later.
RECONNECT_POLL_S = 1.0
# How often to check the link while nothing is written (static scene, all off):
# without a write, a replugged speaker would otherwise stay in its default look.
LINK_CHECK_S = 1.0
SKIP_LOG_INTERVAL_S = 5.0
# LED output rate, fixed. Why: a hidraw write takes microseconds, while the
# fps slider only gates the expensive screen capture; the lights must refresh
# smoothly regardless of the capture rate, so colors are interpolated between
# captures at this rate instead of stepping at cfg fps.
OUTPUT_FPS = 60

DEFAULT_COLOR = [128, 128, 128]
WHITE_COLOR = [255, 255, 255]
# Lit zones never emit darker than this fraction of full scale (max color
# channel): the user wants the lights to keep glowing even on a black
# screen ("never turn off completely"), and the black-screen glow lands
# AT this floor. ceil(0.05 * 255) = 13.
MIN_BRIGHTNESS_FRACTION = 0.05
# brightness/smoothness are UI scales (0-100); the protocol wants 0-10 and an
# EMA alpha. Mapping helpers are unit-tested, so keep them pure.
DEFAULT_CONFIG_V2 = {
    "version": 2,
    "global": {"brightness": 80, "fps": 10, "smoothness": 26, "autostart": False,
               "vividness": 0, "fade_on_lock": True, "lights_on": True},
    "zones": [{"style": "ambient", "color": list(DEFAULT_COLOR), "hue_offset": 0}
              for _ in range(4)],
}


def ui_brightness_to_protocol(b):
    """UI brightness 0-100 -> protocol brightness 0-10."""
    return max(0, min(10, int(round(b * 10 / 100))))


def ui_smoothness_to_alpha(s):
    """UI smoothness 0-100 -> EMA alpha, linear: 0 -> 0.05, 100 -> 1.0."""
    return 0.05 + 0.95 * (max(0, min(100, s)) / 100.0)


def hsv_to_rgb(h, s, v):
    """Standard HSV -> RGB; h in degrees, s/v in 0..1. Stdlib only."""
    h = h % 360.0
    sector = int(h // 60) % 6
    f = h / 60.0 - int(h // 60)
    p = v * (1.0 - s)
    q = v * (1.0 - f * s)
    t = v * (1.0 - (1.0 - f) * s)
    r, g, b = [
        (v, t, p), (q, v, p), (p, v, t),
        (p, q, v), (t, p, v), (v, p, q),
    ][sector]
    return tuple(int(round(255.0 * x)) for x in (r, g, b))


def _clamp_int(value, lo, hi, default):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError, OverflowError):  # Overflow: JSON Infinity
        return default


def _clamp_color(value, default):
    if isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            return [max(0, min(255, int(round(c)))) for c in value]
        except (TypeError, ValueError, OverflowError):
            pass
    return list(default)


def _zone(style, color=None, hue_offset=0):
    return {"style": style,
            "color": list(color if color is not None else DEFAULT_COLOR),
            "hue_offset": hue_offset}


def migrate_v1_to_v2(raw):
    """v1 config dict -> v2 dict. Pure: raw is not mutated.

    Mode fans out to per-zone styles; zones[i] == false wins over the mode
    (that zone becomes off). brightness/fps/smoothness/autostart -> global.
    """
    mode = raw.get("mode") if raw.get("mode") in VALID_MODES else "ambient"
    zones_on = raw.get("zones")
    if not (isinstance(zones_on, list) and len(zones_on) == 4):
        zones_on = [True] * 4
    left = _clamp_color(raw.get("static_left"), DEFAULT_COLOR)
    right = _clamp_color(raw.get("static_right"), DEFAULT_COLOR)
    zones = []
    for i in range(4):
        if not zones_on[i]:
            zones.append(_zone("off", [0, 0, 0]))
        elif mode == "static":
            zones.append(_zone("static", left if i < 2 else right))
        elif mode == "cycle":
            zones.append(_zone("cycle", WHITE_COLOR, 60 if i >= 2 else 0))
        elif mode == "breath":
            zones.append(_zone("breath", WHITE_COLOR))
        elif mode == "off":
            zones.append(_zone("off", [0, 0, 0]))
        else:  # ambient
            zones.append(_zone("ambient"))
    return {
        "version": 2,
        "global": {
            "brightness": _clamp_int(raw.get("brightness"), 0, 100,
                                     DEFAULT_CONFIG_V2["global"]["brightness"]),
            "fps": _clamp_int(raw.get("fps"), 1, 30,
                              DEFAULT_CONFIG_V2["global"]["fps"]),
            "smoothness": _clamp_int(raw.get("smoothness"), 0, 100,
                                     DEFAULT_CONFIG_V2["global"]["smoothness"]),
            "autostart": bool(raw.get("autostart", False)),
            "vividness": 0,
            "fade_on_lock": True,
            "lights_on": True,
        },
        "zones": zones,
    }


def sanitize_v2(raw):
    """Daemon view: accepts v1 (legacy) or v2 dicts; v1 is migrated first,
    then per-zone defaults are filled (style ambient, gray, offset 0) and
    every range clamped. Pure."""
    if not isinstance(raw, dict):
        raw = {}
    if raw.get("version") != 2:
        raw = migrate_v1_to_v2(raw)
    g = raw.get("global")
    if not isinstance(g, dict):
        g = {}
    zin = raw.get("zones")
    zones = []
    for i in range(4):
        z = (zin[i] if isinstance(zin, list) and i < len(zin)
             and isinstance(zin[i], dict) else {})
        style = z.get("style")
        zones.append({
            "style": style if style in VALID_MODES else "ambient",
            "color": _clamp_color(z.get("color"), DEFAULT_COLOR),
            "hue_offset": _clamp_int(z.get("hue_offset"), 0, 359, 0),
        })
    return {
        "version": 2,
        "global": {
            "brightness": _clamp_int(g.get("brightness"), 0, 100,
                                     DEFAULT_CONFIG_V2["global"]["brightness"]),
            "fps": _clamp_int(g.get("fps"), 1, 30,
                              DEFAULT_CONFIG_V2["global"]["fps"]),
            "smoothness": _clamp_int(g.get("smoothness"), 0, 100,
                                     DEFAULT_CONFIG_V2["global"]["smoothness"]),
            "autostart": bool(g.get("autostart", False)),
            "vividness": _clamp_int(g.get("vividness"), 0, 100, 0),
            "fade_on_lock": bool(g.get("fade_on_lock", True)),
            "lights_on": bool(g.get("lights_on", True)),
        },
        "zones": zones,
    }


def write_json(path, data):
    """Replace a JSON file atomically: readers see the old or the new file,
    never a partial one. The temp name is unique, so two writers cannot
    rename each other's file away."""
    handle, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".",
                                   prefix=".%s." % os.path.basename(path),
                                   suffix=".tmp")
    try:
        with os.fdopen(handle, "w") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_config(path, fallback=None):
    """Return (sanitized v2 cfg, mtime). Creates the dir and a default v2
    file if missing. A v1 file is migrated in place: original bytes copied
    to <path>.v1.bak (kept if one already exists), file rewritten as v2.
    An unreadable file yields `fallback` (the daemon's running config, so an
    editor's half-saved file cannot flip the lights) or the defaults."""
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    if not os.path.exists(path):
        write_json(path, DEFAULT_CONFIG_V2)
    # Before the read: a save landing in between then triggers one more
    # reload instead of being missed.
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    raw = None
    try:
        with open(path) as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as exc:
        print("config unreadable (%s); %s" % (
            exc, "using defaults" if fallback is None else "keeping the current one"),
            file=sys.stderr)
        if fallback is not None:
            return fallback, mtime
    if isinstance(raw, dict) and raw.get("version") != 2:
        v2 = migrate_v1_to_v2(raw)
        try:
            bak = path + ".v1.bak"
            if not os.path.exists(bak):
                shutil.copyfile(path, bak)
            write_json(path, v2)
        except OSError as exc:
            # Migration is best effort: an unwritable dir must not kill the
            # daemon, the in-memory v2 cfg still drives the lights.
            print("config migration not persisted (%s); using in-memory v2" % exc,
                  file=sys.stderr)
        raw = v2
    return sanitize_v2(raw), mtime


def runtime_path(config_path, kind):
    """File shared with the control panels while the daemon runs, one set per
    config file; None without a runtime directory."""
    directory = os.environ.get("XDG_RUNTIME_DIR")
    if not directory:
        return None
    key = zlib.crc32(os.path.abspath(config_path).encode())
    return os.path.join(directory, "arena-7-lighting-%08x.%s" % (key, kind))


class LiveColors:
    """Publishes the colors on the speakers for the panels' drawing. One short
    write in place (memory, not disk), and only when something changed."""

    def __init__(self, path):
        self._path, self._fd = path, None
        self._last, self._next = None, 0.0
        if path is not None:
            try:
                self._fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
            except OSError as exc:
                print("live colors not available: %s" % exc, file=sys.stderr)

    def publish(self, zones, now):
        if self._fd is None or zones == self._last or now < self._next:
            return
        self._last, self._next = list(zones), now + LIVE_INTERVAL_S
        os.pwrite(self._fd, b"".join(b"#%02X%02X%02X " % tuple(c) for c in zones), 0)

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
            try:
                os.unlink(self._path)
            except OSError:
                pass


def take_identify(path):
    """Zone 0..3 a panel wants to see blink, or None. Takes the request away."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_CLOEXEC)) as fh:
            text = fh.read(8)
        os.unlink(path)
    except (OSError, TypeError):  # TypeError: no runtime directory
        return None
    return int(text) if text.strip() in ("0", "1", "2", "3") else None


def zone_effect_color(zone, now):
    """Fresh per-output-tick color for static/cycle/breath (no lerp: these
    are already smooth at OUTPUT_FPS). off -> black."""
    style = zone["style"]
    if style == "static":
        return tuple(zone["color"])
    if style == "cycle":
        hue = (now * 360.0 / CYCLE_PERIOD_S + zone["hue_offset"]) % 360.0
        return hsv_to_rgb(hue, 1.0, 1.0)
    if style == "breath":
        factor = 0.5 - 0.5 * math.cos(2.0 * math.pi * now / BREATH_PERIOD_S)
        top = max(zone["color"])
        if top:
            # Stop at the floor here: rounding to black first would make
            # floor_color flash neutral grey at every trough.
            factor = max(factor, brightness_floor() / top)
        return tuple(int(round(c * factor)) for c in zone["color"])
    return (0, 0, 0)


def brightness_floor():
    """Lowest allowed value of a lit zone's brightest channel."""
    return math.ceil(MIN_BRIGHTNESS_FRACTION * 255)


def floor_color(color):
    """Keep a lit zone's final color at/above the brightness floor: a color
    below the floor is scaled up proportionally (hue kept) and a color at/
    above is never dimmed. Pure black has no direction: it glows NEUTRAL at
    the floor (grey), whatever the zone's configured color — a dark video
    must not light the speakers in the selected color."""
    floor = brightness_floor()
    if color == (0, 0, 0):
        return (floor, floor, floor)
    top = max(color)
    if top >= floor:
        return tuple(color)  # lift-only: never dim a non-black color
    scale = floor / top
    return tuple(int(round(c * scale)) for c in color)


def fill_to_floor(color):
    """Bring a sampled screen color up to the floor by adding grey: black gives
    the neutral glow and a nearly black sample almost the same, so dark video
    neither jumps nor flashes tinted. At/above the floor it is unchanged."""
    lift = max(0, brightness_floor() - max(color))
    return tuple(c + lift for c in color)


def build_zones(cfg, now, ambient):
    """Per-zone colors for one output tick. `ambient` = (left, right) colors
    for the ambient sides (lerped between captures in the loop; raw sample
    on dry-run). Ambient zones take their side color, off zones black. Lit
    zones pass through the brightness floor (floor_color; fill_to_floor for
    screen colors) — the one chokepoint feeding both the device frame and the
    --no-device lines."""
    zones = []
    for i, z in enumerate(cfg["zones"]):
        style = z["style"]
        if style == "ambient":
            zones.append(fill_to_floor(ambient[i // 2]))
        elif style == "off":
            zones.append((0, 0, 0))
        else:
            zones.append(floor_color(zone_effect_color(z, now)))
    return zones


def build_masked_frame(cfg, zones, brightness, blink=None):
    """Off-styled zones get the per-zone brightness byte 0 (color already
    black); every other zone runs at the global brightness. A zone being
    identified (blink) is always at full brightness."""
    frame = bytearray(arena_rgb.build_frame(zones, brightness))
    for i, z in enumerate(cfg["zones"]):
        off = arena_rgb.ZONE_OFFSET + i * arena_rgb.ZONE_SIZE
        if i == blink:
            frame[off + 5] = 10  # per-zone brightness byte
        elif z["style"] == "off":
            frame[off + 5] = 0
    return bytes(frame)


def summary_line(cfg, zones, brightness):
    parts = []
    for i, (z, c) in enumerate(zip(cfg["zones"], zones)):
        label = z["style"]
        if label == "cycle":
            label += "+%d" % z["hue_offset"]
        parts.append("z%d=%s(%d,%d,%d)" % (i, label, c[0], c[1], c[2]))
    return "%s b=%d" % (" ".join(parts), brightness)


def lerp_color(a, b, t):
    return tuple(int(round(p + (n - p) * t)) for p, n in zip(a, b))


def capture_sides(screen, state, global_cfg):
    """Sample the screen once; returns the smoothed (left, right) colors.
    Waits at most one capture interval for the screen to change."""
    state["alpha"] = ui_smoothness_to_alpha(global_cfg["smoothness"])
    state["vivid"] = global_cfg["vividness"] / 100.0
    return screen.sample(state, 1.0 / global_cfg["fps"])


def link_alive(fh):
    """False once the open hidraw node's device is gone (the kernel then
    reports POLLERR/POLLHUP on it). Costs no USB traffic."""
    try:
        poller = select.poll()
        poller.register(fh.fileno(), 0)
        return not any(ev & (select.POLLERR | select.POLLHUP | select.POLLNVAL)
                       for _fd, ev in poller.poll(0))
    except (OSError, ValueError):
        return False


def seconds_asleep():
    """Time spent suspended since boot: only this clock runs on meanwhile."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def run_loop(args, cfg, mtime, state):
    """Main loop; emits frames (print or hidraw) until --seconds elapses.
    On device loss it waits for the device and resends instead of crashing;
    a --seconds deadline still stops the wait cleanly (rc 0)."""
    deadline = None if args.seconds is None else time.monotonic() + args.seconds
    fh = None
    if not args.no_device and args.parent is None:
        path, name = arena_rgb.find_hidraw()
        if path is None:
            print("Arena 7 lighting interface not found (%s); check 'lsusb' / "
                  "hidraw sysfs" % arena_rgb.VIDPID, file=sys.stderr)
            return 1
        try:
            fh = open(path, "wb")
        except PermissionError:
            print("permission denied on %s: run with sudo, or install the "
                  "udev rule (see README)" % path, file=sys.stderr)
            return 2
        print("using %s (%s)" % (path, name), file=sys.stderr)

    # Last successfully written frame. A static scene never changes, so
    # identical frames are skipped instead of streamed at 60 Hz: the
    # constant firehose is what keeps resetting the speaker's USB link.
    last_frame = None

    def orphaned():
        return args.parent is not None and os.getppid() != args.parent

    next_link_check = time.monotonic() + LINK_CHECK_S
    asleep = seconds_asleep()

    def wait_for_device():
        """Poll until the device reappears; returns the new handle, or None
        when the deadline passes or the parent ends first (caller then exits
        cleanly)."""
        last_error = None
        while True:
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
            if orphaned():
                return None
            path, name = arena_rgb.find_hidraw()
            if path is not None:
                try:
                    new_fh = open(path, "wb")
                except OSError as exc:
                    # Normal while the speaker re-enumerates: the node shows
                    # up before udev applies the rule, or is gone again.
                    if str(exc) != last_error:
                        last_error = str(exc)
                        print("cannot open %s yet (%s); retrying" % (path, exc),
                              file=sys.stderr)
                else:
                    print("Arena 7 connected: %s (%s)" % (path, name),
                          file=sys.stderr)
                    return new_fh
            time.sleep(min(RECONNECT_POLL_S, remaining)
                       if deadline is not None else RECONNECT_POLL_S)

    def emit(frame, zones, brightness, repeat=False):
        """Returns False when the loop must stop (deadline passed while the
        device was gone). repeat: send an unchanged frame again every
        LINK_CHECK_S."""
        nonlocal fh, last_frame, next_link_check, asleep
        if args.no_device:
            print(summary_line(cfg, zones, brightness), flush=True)
            return True
        if frame == last_frame:
            ts = time.monotonic()
            if ts < next_link_check:
                return True
            next_link_check = ts + LINK_CHECK_S
            slept, asleep = seconds_asleep() - asleep, seconds_asleep()
            # After a suspend the speaker may have lost its colors without
            # its device node going away: send the frame again.
            if not repeat and slept < 1.0 and link_alive(fh):
                return True
        while True:
            try:
                fh.write(frame)
                # Flush every frame: hidraw writes are buffered (~8 KB), and 64-byte
                # frames at the 60 Hz output rate would batch for seconds before
                # reaching the device, which only reacts to complete reports (proved
                # live: daemon ran minutes while the speakers kept the previous
                # single-shot frame).
                fh.flush()
            except OSError as exc:
                # The speaker's USB link resets under load (journal: OSError
                # 71/19 on write/flush/close). Crashing into the systemd
                # restart loop makes the drops worse: wait it out instead.
                print("Arena 7 link lost (%s); waiting for the device" % exc,
                      file=sys.stderr)
                try:
                    fh.close()
                except OSError:
                    pass  # the device is already gone; closing must not raise
                fh = wait_for_device()
                if fh is None:
                    return False
                last_frame = None  # reset speaker lost its LED state: resend
                continue
            last_frame = frame
            return True

    if args.parent is not None and not args.no_device:
        fh = wait_for_device()
        if fh is None:
            return 0
    next_output = time.monotonic()
    next_capture = next_output  # capture schedule (only when a zone is ambient)
    watch = SessionWatch()
    # 0 = faded out (switched off, locked or going to sleep)
    level = 1.0 if cfg["global"]["lights_on"] else 0.0
    was_fading_out = False
    last_tick = next_output
    # --no-device runs beside the real daemon: they leave its files alone.
    identify_path = None if args.no_device else runtime_path(args.config, "identify")
    take_identify(identify_path)  # an old request, nobody waits for it
    live = LiveColors(None if args.no_device else runtime_path(args.config, "live"))
    blink, blink_start = None, 0.0
    # One worker, at most one capture in flight; only it touches `state` and
    # `screen`.
    screen = Screen()
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    capture = None
    # Displayed (left, right) moves from lerp_from to target over lerp_time;
    # black until the first successful capture (a failed one holds steady).
    black = ((0, 0, 0), (0, 0, 0))
    ambient = lerp_from = target = black
    lerp_start = next_output
    lerp_time = 1.0
    off_sent = False
    skip_count = 0
    last_skip_log = 0.0
    try:
        while True:
            now = time.monotonic()
            if orphaned() or (deadline is not None and now >= deadline):
                break
            try:
                if os.path.getmtime(args.config) != mtime:
                    cfg, mtime = load_config(args.config, fallback=cfg)
                    off_sent = False
            except OSError:
                pass
            requested = take_identify(identify_path)
            if requested is not None:
                blink, blink_start = requested, now
            elif blink is not None and now - blink_start >= IDENTIFY_S:
                blink = None
            fade_out = (not cfg["global"]["lights_on"]
                        or (watch.dark and cfg["global"]["fade_on_lock"]))
            if fade_out != was_fading_out:
                was_fading_out = fade_out
                print("lights fade %s (locked: %s, going to sleep: %s, switched on: %s)" % (
                    "out" if fade_out else "in", watch.locked, watch.sleeping,
                    cfg["global"]["lights_on"]), file=sys.stderr)
            unlit = (all(z["style"] == "off" for z in cfg["zones"])
                     or (fade_out and level == 0.0))
            if watch.sleeping and (unlit or not fade_out):
                watch.let_sleep()  # the last frame is out, or stays as it is
            if unlit and blink is None:
                if not off_sent or not args.no_device:
                    frame = build_masked_frame(cfg, [(0, 0, 0)] * 4, 0)
                    # Repeated: the speakers stayed lit behind the lock screen
                    # although the one black frame was sent (2026-12-27).
                    if not emit(frame, [(0, 0, 0)] * 4, 0, repeat=True):
                        break
                    off_sent = True
                live.publish([(0, 0, 0)] * 4, now)
                time.sleep(OFF_POLL_S if deadline is None else
                           max(0.0, min(OFF_POLL_S, deadline - time.monotonic())))
                next_output = last_tick = time.monotonic()
                continue
            off_sent = False
            if now < next_output:
                time.sleep(next_output - now)
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    break
            styles = [z["style"] for z in cfg["zones"]]
            if "ambient" in styles:
                interval = 1.0 / cfg["global"]["fps"]
                if capture is not None and capture.done():
                    try:
                        sides = capture.result()
                    except (RuntimeError, ValueError, OSError) as exc:
                        # Keep the target: the displayed color holds steady
                        # instead of dying. Throttled: a persistently failing
                        # capture (e.g. grim hanging) would otherwise log
                        # every attempt.
                        skip_count += 1
                        if skip_count == 1 or now - last_skip_log >= SKIP_LOG_INTERVAL_S:
                            print("frame skipped (%d so far): %s" % (skip_count, exc),
                                  file=sys.stderr)
                            last_skip_log = now
                    else:
                        # Start from what is shown now, so a new target never
                        # jumps; stretch over the real capture interval when
                        # grim cannot keep up with the configured rate.
                        lerp_from, target = ambient, sides
                        lerp_time = max(interval, min(1.0, now - lerp_start))
                        lerp_start = now
                    capture = None
                if capture is None and now >= next_capture:
                    capture = pool.submit(capture_sides, screen, state, cfg["global"])
                    next_capture = max(next_capture + interval, now)
                t = max(0.0, min(1.0, (now - lerp_start) / lerp_time))
                ambient = tuple(lerp_color(p, n, t)
                                for p, n in zip(lerp_from, target))
            step = min(now - last_tick, 0.1) / FADE_S
            last_tick = now
            level = max(0.0, level - step) if fade_out else min(1.0, level + step)
            zones = build_zones(cfg, now, ambient)
            if level < 1.0:
                zones = [lerp_color((0, 0, 0), c, level) for c in zones]
            if blink is not None:
                lit = (now - blink_start) % IDENTIFY_BLINK_S < IDENTIFY_BLINK_S / 2
                zones[blink] = tuple(WHITE_COLOR) if lit else (0, 0, 0)
            brightness = ui_brightness_to_protocol(cfg["global"]["brightness"])
            frame = build_masked_frame(cfg, zones, brightness, blink)
            if not emit(frame, zones, brightness):
                break
            live.publish(zones, now)
            next_output += 1.0 / OUTPUT_FPS
            if next_output < now:
                next_output = now
    finally:
        live.close()
        watch.close()
        pool.shutdown(wait=True)  # at most grim's 2 s timeout
        screen.close()
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass  # device already gone: a raising close must not mask the exit
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="Arena 7 Lighting daemon")
    parser.add_argument("--config", default=CONFIG_PATH, help="config JSON path")
    parser.add_argument("--no-device", action="store_true",
                        help="print one per-zone frame line per OUTPUT tick "
                             "(~60/s) instead of opening the device")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the first frame in hex and exit")
    parser.add_argument("--seconds", type=float, default=None,
                        help="exit after N seconds")
    parser.add_argument("--parent", type=int, metavar="PID",
                        help="run for this parent process: wait for the speakers "
                             "instead of exiting, and end when it is gone")
    args = parser.parse_args(argv)

    cfg, mtime = load_config(args.config)
    state = {}

    if args.dry_run:
        try:
            if any(z["style"] == "ambient" for z in cfg["zones"]):
                ambient = capture_sides(Screen(), state, cfg["global"])
            else:
                ambient = ((0, 0, 0), (0, 0, 0))
            zones = build_zones(cfg, time.monotonic(), ambient)
        except (RuntimeError, ValueError, OSError) as exc:
            print("first frame failed: %s" % exc, file=sys.stderr)
            return 1
        brightness = ui_brightness_to_protocol(cfg["global"]["brightness"])
        frame = build_masked_frame(cfg, zones, brightness)
        arena_rgb.print_frame(frame, "dry-run")
        return 0

    try:
        return run_loop(args, cfg, mtime, state)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    # A normal exit on "stop", so the live colors file goes away.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    sys.exit(main(sys.argv[1:]))