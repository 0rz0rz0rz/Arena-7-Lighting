#!/usr/bin/env python3
"""Daemon hardening tests for arena-7-lighting/ambient.py (USB link-loss).

Sandboxed: temp config dirs, fake hidraw handles and mocks only — never
opens /dev/hidraw*, never reads the real ~/.config/arena-7-lighting/, never
touches the running service. Zone styles are static/cycle (never ambient),
which keeps run_loop away from grim screen capture: no display needed.

Against the unmodified firehose daemon the behaviour tests are EXPECTED RED
for the right reason: the static scene writes ~30 frames (1920 bytes) in
0.5 s instead of one, and the loss tests die with OSError propagating out
of run_loop (plus the ENODEV close in its finally). The guard tests
(startup exit codes, --no-device output) pass on both versions.

The brightness-floor tests pin the 15% floor (39 = ceil(0.15*255)): non-black
colors lift to the floor (never dimmed), a pure-black sample glows NEUTRAL
(39,39,39) whatever the zone's configured color, and "off" stays dark.
"""

import argparse
import io
import json
import math
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
# ambient.py lives in the hyphenated arena-7-lighting/ dir and imports
# arena_rgb + sampler flatly, so the dir goes on sys.path (not importable
# as a package name).
sys.path.insert(0, str(ROOT / "arena-7-lighting"))

import ambient  # noqa: E402
import arena_rgb  # noqa: E402  (same module object ambient.arena_rgb resolves to)

# Never opened for real: either open() is patched, or find_hidraw points at
# a temp file inside the test's own TemporaryDirectory.
FAKE_PATH = "/dev/hidraw-test-fake"


def write_config(root, style="static", color=(255, 0, 0), zones=None):
    """v2 config in the temp dir. static/cycle keep run_loop away from grim;
    ambient zones only run through run_loop with capture_ppm patched (the
    build_zones unit tests never loop, so they need no display either)."""
    path = os.path.join(root, "config.json")
    if zones is None:
        zones = [{"style": style, "color": list(color), "hue_offset": 0}
                 for _ in range(4)]
    cfg = {
        "version": 2,
        "global": {"brightness": 80, "fps": 10, "smoothness": 26,
                   "autostart": False},
        "zones": zones,
    }
    with open(path, "w") as fh:
        json.dump(cfg, fh)
    return path


# Valid P6 stream, pure black: what a black screen samples (the sampler's
# glow floor leaves median 0 alone).
BLACK_PPM = b"P6\n2 2\n255\n" + b"\x00" * 12


def zone_rgb(frame, i):
    """The (R, G, B) bytes zone i carries in a 64-byte frame."""
    off = arena_rgb.ZONE_OFFSET + i * arena_rgb.ZONE_SIZE
    return tuple(frame[off:off + 3])


def zone_brightness(frame, i):
    off = arena_rgb.ZONE_OFFSET + i * arena_rgb.ZONE_SIZE
    return frame[off + 5]


def floor_channel():
    """Minimum allowed max-channel for a lit zone. References the daemon's
    constant, not a magic number; the getattr default keeps tests red on
    bytes (not AttributeError) before the constant exists."""
    return math.ceil(getattr(ambient, "MIN_BRIGHTNESS_FRACTION", 0.15) * 255)


def make_args(config_path, no_device=False, seconds=None):
    return argparse.Namespace(config=config_path, no_device=no_device,
                              seconds=seconds)


class FakeDevice:
    """Fake hidraw handle mirroring the journal's dead-device behaviour.

    fail_on="write": first write lands, later writes raise OSError(19)
    (device vanished mid-stream). fail_on="flush": the write buffers fine
    but flush sees the dead device. close() raises OSError(19) unless
    close_raises=False (a reconnected device closes cleanly).
    """

    def __init__(self, fail_on=None, close_raises=True):
        self.frames = []
        self._writes = 0
        self._fail_on = fail_on
        self._close_raises = close_raises

    def write(self, data):
        self._writes += 1
        if self._fail_on == "write" and self._writes > 1:
            raise OSError(19, "No such device")
        self.frames.append(bytes(data))

    def flush(self):
        if self._fail_on == "flush":
            raise OSError(19, "No such device")

    def close(self):
        if self._close_raises:
            raise OSError(19, "No such device")


class StaticSceneWritesOnceTest(unittest.TestCase):
    """Done-when: a static scene writes exactly one frame per connection,
    not 60/s."""

    def test_one_frame_per_connection(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (255, 0, 0))
            cfg, mtime = ambient.load_config(config_path)
            device_file = os.path.join(root, "hidraw-fake")
            args = make_args(config_path, seconds=0.5)
            stderr = io.StringIO()
            with patch.object(arena_rgb, "find_hidraw",
                              return_value=(device_file, "hidrawTEST")), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 0)
            with open(device_file, "rb") as fh:
                data = fh.read()
            self.assertEqual(
                len(data), 64,
                "expected exactly one 64-byte frame, got %d bytes "
                "(%.1f frames at 64 B)" % (len(data), len(data) / 64.0))
            expected = ambient.build_masked_frame(
                cfg, [(255, 0, 0)] * 4, ambient.ui_brightness_to_protocol(80))
            self.assertEqual(data, expected)


class ReconnectAfterLossTest(unittest.TestCase):
    """Done-when: device loss mid-run -> the daemon waits, reconnects,
    resends and keeps running; the process does not exit."""

    def test_loss_midrun_reconnects_and_keeps_running(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            # cycle: the frame changes every tick, so writes actually hit
            # the dead device (a static frame would be skipped by the
            # identical-frame cache and never notice the loss).
            config_path = write_config(root, "cycle")
            cfg, mtime = ambient.load_config(config_path)
            fh1 = FakeDevice(fail_on="write")     # dies after the first frame
            fh2 = FakeDevice(close_raises=False)  # the reconnected device
            args = make_args(config_path, seconds=0.6)
            stderr = io.StringIO()
            # find_hidraw: startup sees the device, two polls miss it, the
            # next poll finds it again; open(): startup handle, then the
            # reopened one. A poll-count change surfaces as StopIteration.
            with patch.object(arena_rgb, "find_hidraw",
                              side_effect=[(FAKE_PATH, "hidrawTEST"),
                                           (None, None), (None, None),
                                           (FAKE_PATH, "hidrawTEST")]), \
                    patch("builtins.open", side_effect=[fh1, fh2]), \
                    patch.object(ambient, "RECONNECT_POLL_S", 0.02,
                                 create=True), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 0, "daemon must not exit on device loss")
            self.assertTrue(fh2.frames,
                            "reconnected handle must receive the resent frame")
            for frame in fh2.frames:
                self.assertEqual(len(frame), 64)
            self.assertIn("link lost", stderr.getvalue())

    def test_reconnect_resends_frame_even_if_identical(self):
        # The reset speaker lost its LED state: after a reconnect the
        # current frame goes out again even when byte-identical to the
        # last successful write (static scene, flush sees the dead device).
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (255, 0, 0))
            cfg, mtime = ambient.load_config(config_path)
            fh1 = FakeDevice(fail_on="flush")
            fh2 = FakeDevice(close_raises=False)
            args = make_args(config_path, seconds=0.4)
            stderr = io.StringIO()
            with patch.object(arena_rgb, "find_hidraw",
                              side_effect=[(FAKE_PATH, "hidrawTEST"),
                                           (FAKE_PATH, "hidrawTEST")]), \
                    patch("builtins.open", side_effect=[fh1, fh2]), \
                    patch.object(ambient, "RECONNECT_POLL_S", 0.02,
                                 create=True), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 0)
            self.assertEqual(len(fh1.frames), 1)
            self.assertEqual(fh2.frames, fh1.frames,
                             "resent frame must be byte-identical to the last write")

    def test_deadline_passes_while_device_is_gone(self):
        # Device gone for good: the --seconds deadline must still stop the
        # wait cleanly — no hang, no traceback, rc 0, link-lost logged once.
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (255, 0, 0))
            cfg, mtime = ambient.load_config(config_path)
            fh1 = FakeDevice(fail_on="flush")  # loss on the very first emit
            calls = []

            def find_after_loss():
                calls.append(1)
                # startup sees the device; every later poll: gone for good
                return ((FAKE_PATH, "hidrawTEST") if len(calls) == 1
                        else (None, None))

            args = make_args(config_path, seconds=0.4)
            stderr = io.StringIO()
            result = {}

            def target():
                try:
                    result["rc"] = ambient.run_loop(args, cfg, mtime, {})
                except BaseException as exc:  # the test asserts no traceback
                    result["error"] = exc

            with patch.object(arena_rgb, "find_hidraw",
                              side_effect=find_after_loss), \
                    patch("builtins.open", side_effect=[fh1]), \
                    patch.object(ambient, "RECONNECT_POLL_S", 0.02,
                                 create=True), \
                    patch.object(sys, "stderr", stderr):
                worker = threading.Thread(target=target, daemon=True)
                worker.start()
                worker.join(5)  # a hang waiting for a device fails here
            self.assertFalse(worker.is_alive(),
                             "daemon hangs while the device is gone")
            self.assertNotIn(
                "error", result,
                "deadline during loss must exit cleanly, not raise: %r"
                % result.get("error"))
            self.assertEqual(result.get("rc"), 0)
            self.assertEqual(stderr.getvalue().count("link lost"), 1,
                             "link-lost must be logged once, not per poll")


class StartupGuardTest(unittest.TestCase):
    """Done-when: startup exit codes unchanged (1 not found, 2 permission)."""

    def test_device_not_found_exits_1(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static")
            cfg, mtime = ambient.load_config(config_path)
            args = make_args(config_path)
            stderr = io.StringIO()
            with patch.object(arena_rgb, "find_hidraw",
                              return_value=(None, None)), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 1)
            self.assertIn("not found", stderr.getvalue())

    def test_permission_error_exits_2(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static")
            cfg, mtime = ambient.load_config(config_path)
            args = make_args(config_path)
            stderr = io.StringIO()
            with patch.object(arena_rgb, "find_hidraw",
                              return_value=(FAKE_PATH, "hidrawTEST")), \
                    patch("builtins.open",
                          side_effect=PermissionError(13, "Permission denied")), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 2)
            self.assertIn("permission denied", stderr.getvalue())


class NoDeviceOutputTest(unittest.TestCase):
    """Done-when: --no-device output shape unchanged (one line per tick)."""

    def test_prints_one_line_per_tick_and_never_opens_device(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (255, 0, 0))
            cfg, mtime = ambient.load_config(config_path)
            args = make_args(config_path, no_device=True, seconds=0.2)
            stdout = io.StringIO()
            with patch.object(sys, "stdout", stdout), \
                    patch("builtins.open", side_effect=AssertionError(
                        "--no-device must not open the device")), \
                    patch.object(arena_rgb, "find_hidraw", side_effect=AssertionError(
                        "--no-device must not scan for the device")):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 0)
            lines = [l for l in stdout.getvalue().splitlines() if l.strip()]
            self.assertGreaterEqual(len(lines), 4,
                                    "expected a line per OUTPUT tick")
            for line in lines:
                self.assertTrue(line.startswith("z0=static(255,0,0)"), line)
                self.assertIn("b=8", line)


class BrightnessFloorTest(unittest.TestCase):
    """15% floor (user: "the lights never turn off completely", then "make
    it 15%", then "no magenta on dark video"): every lit zone stays at/above
    the floor, a pure-black sample glows NEUTRAL (floor, floor, floor)
    whatever the configured color, style "off" stays fully dark."""

    def test_black_ambient_glow_is_neutral_at_floor(self):
        # Black screen (the dark-video case): the ambient sides sample
        # (0,0,0); whatever the configured color, the glow must be the
        # neutral floor grey — not the selected color.
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "ambient", (10, 20, 30))
            cfg, _ = ambient.load_config(config_path)
            zones = ambient.build_zones(cfg, 0.0, ((0, 0, 0), (0, 0, 0)))
            frame = ambient.build_masked_frame(cfg, zones, 8)
            floor = floor_channel()
            for i in range(4):
                self.assertEqual(zone_rgb(frame, i), (floor, floor, floor))

    def test_bright_configured_color_on_black_glow_is_neutral(self):
        # The live config: ambient zones, configured color (249, 0, 255)
        # magenta. On a dark-video black screen the speakers must NOT glow
        # magenta — neutral floor grey, whatever the configured color.
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "ambient", (249, 0, 255))
            cfg, _ = ambient.load_config(config_path)
            zones = ambient.build_zones(cfg, 0.0, ((0, 0, 0), (0, 0, 0)))
            frame = ambient.build_masked_frame(cfg, zones, 8)
            rgb = zone_rgb(frame, 0)
            self.assertEqual(rgb, (39, 39, 39))
            self.assertLess(max(rgb), 255)  # not the full selected color

    def test_dim_color_lifted_proportionally_hue_kept(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (10, 20, 30))
            cfg, _ = ambient.load_config(config_path)
            zones = ambient.build_zones(cfg, 0.0, ((0, 0, 0), (0, 0, 0)))
            frame = ambient.build_masked_frame(cfg, zones, 8)
            rgb = zone_rgb(frame, 0)
            self.assertGreaterEqual(max(rgb), floor_channel())
            self.assertEqual(rgb, (13, 26, 39))  # 1:2:3 kept, max at floor

    def test_bright_color_untouched(self):
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "static", (200, 100, 50))
            cfg, _ = ambient.load_config(config_path)
            zones = ambient.build_zones(cfg, 0.0, ((0, 0, 0), (0, 0, 0)))
            frame = ambient.build_masked_frame(cfg, zones, 8)
            self.assertEqual(zone_rgb(frame, 0), (200, 100, 50))

    def test_off_zone_stays_dark_with_black_screen(self):
        mixed = [
            {"style": "ambient", "color": [10, 20, 30], "hue_offset": 0},
            {"style": "off", "color": [255, 0, 0], "hue_offset": 0},
            {"style": "ambient", "color": [10, 20, 30], "hue_offset": 0},
            {"style": "static", "color": [10, 20, 30], "hue_offset": 0},
        ]
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, zones=mixed)
            cfg, _ = ambient.load_config(config_path)
            zones = ambient.build_zones(cfg, 0.0, ((0, 0, 0), (0, 0, 0)))
            frame = ambient.build_masked_frame(cfg, zones, 8)
            floor = floor_channel()
            self.assertEqual(zone_rgb(frame, 1), (0, 0, 0))
            self.assertEqual(zone_brightness(frame, 1), 0)
            for i in (0, 2, 3):
                self.assertGreaterEqual(max(zone_rgb(frame, i)), floor)

    def test_black_screen_writes_one_floored_frame(self):
        # Integration: ambient zones + a black screen through run_loop. The
        # floor must not break skip-identical (one frame per connection) nor
        # the emitted bytes (all lit zones at/above the floor).
        with tempfile.TemporaryDirectory(prefix="arena-daemon-") as root:
            config_path = write_config(root, "ambient", (10, 20, 30))
            cfg, mtime = ambient.load_config(config_path)
            device_file = os.path.join(root, "hidraw-fake")
            args = make_args(config_path, seconds=0.5)
            stderr = io.StringIO()
            with patch.object(arena_rgb, "find_hidraw",
                              return_value=(device_file, "hidrawTEST")), \
                    patch.object(ambient, "capture_ppm",
                                 side_effect=lambda: BLACK_PPM), \
                    patch.object(sys, "stderr", stderr):
                rc = ambient.run_loop(args, cfg, mtime, {})
            self.assertEqual(rc, 0)
            with open(device_file, "rb") as fh:
                data = fh.read()
            self.assertEqual(
                len(data), 64,
                "black screen must stay one frame per connection, got %d bytes"
                % len(data))
            floor = floor_channel()
            for i in range(4):
                self.assertGreaterEqual(
                    max(zone_rgb(data, i)), floor,
                    "zone %d below the floor in the emitted frame: %r"
                    % (i, zone_rgb(data, i)))


if __name__ == "__main__":
    unittest.main(verbosity=2)