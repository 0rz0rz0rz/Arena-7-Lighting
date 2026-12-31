"""Capture and sampling tests. A fake compositor on a socket stands in for Wayland, so
nothing here looks at the real screen."""

import contextlib
import io
import mmap
import os
import socket
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from host_support import ROOT

if str(ROOT / "arena-7-lighting-app") not in sys.path:
    sys.path.insert(0, str(ROOT / "arena-7-lighting-app"))

import sampler  # noqa: E402
import wlcapture  # noqa: E402

GLOBALS = ("wl_shm", "wl_output", "ext_output_image_capture_source_manager_v1",
           "ext_image_copy_capture_manager_v1")


class FakeCompositor:
    """Speaks just enough of the protocol. `frames`: what each capture request gets: a gray
    value to paint, None (screen unchanged: no answer) or a (width, height) mode change."""

    def __init__(self, test, frames, interfaces=GLOBALS, transform=0, size=(8, 4)):
        root = tempfile.TemporaryDirectory(prefix="arena-wl-")
        test.addCleanup(root.cleanup)
        env = patch.dict(os.environ, {"XDG_RUNTIME_DIR": root.name, "WAYLAND_DISPLAY": "wl-test"})
        env.start()
        test.addCleanup(env.stop)
        self.frames, self.interfaces, self.transform, self.size = list(frames), interfaces, transform, size
        self.error = self.sock = None
        self.objects = {1: "wl_display"}
        self.pools = {}
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(os.path.join(root.name, "wl-test"))
        self.server.listen(1)
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        test.addCleanup(self.finish, test)

    def finish(self, test):
        self.server.close()
        self.thread.join(5)
        test.assertIsNone(self.error)

    def event(self, obj, opcode, payload=b""):
        self.sock.sendall(struct.pack("=II", obj, (len(payload) + 8) << 16 | opcode) + payload)

    def constraints(self):
        self.event(self.session, 0, struct.pack("=II", *self.size))
        self.event(self.session, 1, struct.pack("=I", 1))
        self.event(self.session, 4)

    def run(self):
        try:
            self.sock, _ = self.server.accept()
            data, fds = b"", []
            while True:
                chunk, new_fds, _flags, _addr = socket.recv_fds(self.sock, 4096, 4)
                if not chunk:
                    break
                data += chunk
                fds += new_fds
                while len(data) >= 8 and len(data) >= struct.unpack_from("=II", data)[1] >> 16:
                    obj, word = struct.unpack_from("=II", data)
                    payload, data = data[8:word >> 16], data[word >> 16:]
                    self.request(obj, self.objects[obj], word & 0xFFFF, payload, fds)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client gave up, as some tests want
        except Exception as exc:
            self.error = exc
        finally:
            for pool in self.pools.values():
                pool.close()
            if self.sock is not None:
                self.sock.close()

    def new(self, obj, kind):
        assert obj not in self.objects, "id %d used twice" % obj
        self.objects[obj] = kind

    def request(self, obj, kind, opcode, payload, fds):
        first = struct.unpack_from("=I", payload)[0] if payload else None
        if kind == "wl_display" and opcode == 1:
            self.new(first, "wl_registry")
            for name, interface in enumerate(self.interfaces, 1):
                self.event(first, 0, struct.pack("=I", name) + wlcapture._string(interface)
                           + struct.pack("=I", 1))
        elif kind == "wl_display":
            self.event(first, 0, struct.pack("=I", 0))
            self.event(1, 1, struct.pack("=I", first))
        elif kind == "wl_registry":
            self.new(struct.unpack("=I", payload[-4:])[0], self.interfaces[first - 1])
        elif kind == GLOBALS[2]:
            self.new(first, "source")
        elif kind == GLOBALS[3]:
            self.session = first
            self.new(first, "session")
            self.constraints()
        elif kind == "wl_shm":
            self.new(first, "pool")
            fd = fds.pop(0)
            self.memory = self.pools[first] = mmap.mmap(fd, struct.unpack("=Ii", payload)[1])
            os.close(fd)
        elif kind == "pool" and opcode == 0:
            self.new(first, "buffer")
            self.buffer_size = struct.unpack("=IiiiiI", payload)[2:4]
        elif kind == "session" and opcode == 0:
            self.new(first, "frame")
        elif kind == "frame" and opcode == 3:
            self.capture(obj)
        elif opcode == 0 and kind in ("source", "buffer", "frame") or kind == "pool":
            del self.objects[obj]
            if kind == "pool" and self.pools[obj] is not self.memory:
                self.pools.pop(obj).close()
            self.event(1, 1, struct.pack("=I", obj))

    def capture(self, frame):
        what = self.frames.pop(0)
        if isinstance(what, tuple):
            self.size = what
            self.constraints()
        if self.buffer_size != self.size:
            self.event(frame, 4, struct.pack("=I", 1))
        elif what is not None:
            self.memory[:] = bytes([what]) * len(self.memory)
            self.event(frame, 0, struct.pack("=I", self.transform))
            self.event(frame, 3)


class WaylandCaptureTest(unittest.TestCase):
    def open(self, *args, **kwargs):
        FakeCompositor(self, *args, **kwargs)
        capture = wlcapture.WaylandCapture()
        self.addCleanup(capture.close)
        return capture

    def test_frames_then_unchanged_screen(self):
        capture = self.open([10, 20, None])
        for value in (10, 20):
            pixels, width, height, rgb = capture.grab(2)
            self.assertEqual((width, height, rgb), (8, 4, (2, 1, 0)))
            self.assertEqual(pixels[:], bytes([value]) * 8 * 4 * 4)
        self.assertIsNone(capture.grab(0.02))
        self.assertIsNone(capture.grab(0.02))  # the same request stays open

    def test_ids_are_reused(self):
        capture = self.open([1] * 50)
        for _ in range(50):
            self.assertIsNotNone(capture.grab(2))
        self.assertLess(capture._next_id, 20)

    def test_resolution_change(self):
        capture = self.open([10, (16, 2), 30])
        capture.grab(2)
        pixels, width, height, _rgb = capture.grab(2)
        self.assertEqual((width, height, pixels[0]), (16, 2, 30))

    def test_unsupported_setups_are_refused(self):
        for interfaces, message in ((GLOBALS + ("wl_output",), "2 monitors"),
                                    (GLOBALS[:3], "has no ext_image_copy")):
            FakeCompositor(self, [], interfaces=interfaces)
            with self.assertRaisesRegex(wlcapture.CaptureError, message):
                wlcapture.WaylandCapture()

    def test_rotated_monitor_is_refused(self):
        with self.assertRaisesRegex(wlcapture.CaptureError, "rotated"):
            self.open([10], transform=1).grab(2)

    def test_no_compositor(self):
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": "/nonexistent"}), \
                self.assertRaises(wlcapture.CaptureError):
            wlcapture.WaylandCapture()


class ScreenTest(unittest.TestCase):
    """Screen picks the source; grim is a stub."""

    def setUp(self):
        for patcher in (patch.object(sampler, "capture_ppm", lambda: b"P6\n2 1\n255\n" + b"\xc8" * 6),
                        patch.dict(os.environ, {"ARENA_CAPTURE": ""})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.log = io.StringIO()

    def sample(self, screen, state=None):
        with contextlib.redirect_stderr(self.log):
            return screen.sample({"alpha": 1.0} if state is None else state, 0.02)

    def test_still_screen_keeps_easing_to_its_colors(self):
        FakeCompositor(self, [200, 100, None])
        screen, state = sampler.Screen(), {"alpha": 0.5}
        self.addCleanup(screen.close)
        reds = [self.sample(screen, state)[0][0] for _ in range(4)]
        self.assertEqual(reds, [200, 150, 125, 112])

    def test_falls_back_to_grim_and_says_so_once(self):
        with patch.object(wlcapture, "WaylandCapture",
                          side_effect=wlcapture.CaptureError("2 monitors")) as direct:
            screen = sampler.Screen()
            for _ in range(3):
                self.assertEqual(self.sample(screen), ((200,) * 3,) * 2)
        self.assertEqual(direct.call_count, 1)  # not retried for every frame
        self.assertEqual(self.log.getvalue().count("grim (2 monitors)"), 1)


    def test_unexpected_errors_fall_back_too(self):
        FakeCompositor(self, [10])
        with patch.object(wlcapture.WaylandCapture, "_make_buffer",
                          side_effect=AttributeError("no such feature")):
            screen = sampler.Screen()
            self.assertEqual(self.sample(screen), ((200,) * 3,) * 2)
        self.assertIn("AttributeError", self.log.getvalue())


class SamplerTest(unittest.TestCase):
    def test_selftest_with_and_without_numpy(self):
        for numpy in {sampler.np, None}:
            with patch.object(sampler, "np", numpy), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(sampler.main(["--selftest"]), 0)

    def test_near_black_never_jumps(self):
        import ambient
        shown = [ambient.fill_to_floor(tuple(round(c) for c in sampler._glow_lift([v, v / 4, v])))
                 for v in range(256)]
        self.assertEqual(shown[0], (13, 13, 13))
        for before, after in zip(shown, shown[1:]):
            self.assertLessEqual(max(abs(a - b) for a, b in zip(before, after)), 4)
            self.assertGreaterEqual(max(after), max(before))


if __name__ == "__main__":
    unittest.main()
