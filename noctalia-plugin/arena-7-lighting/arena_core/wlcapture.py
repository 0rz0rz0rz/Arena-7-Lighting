#!/usr/bin/env python3
"""Screen capture over Wayland's ext-image-copy-capture-v1. Stdlib only.

Much cheaper than running grim per frame: one connection and one shared-memory
buffer are reused, there is no 11 MB pipe, and the compositor only answers when
the screen has changed, so a still screen costs nothing.

Handles what the lights need: one monitor, not rotated, 8 bits per channel.
Anything else raises CaptureError and the caller uses grim.
"""

import mmap
import os
import select
import socket
import struct
import tempfile
import time

HANDSHAKE_TIMEOUT_S = 2.0
# wl_shm format -> offsets of R, G, B in a 4-byte pixel (names are little-endian).
FORMATS = {
    1: (2, 1, 0),           # XRGB8888
    0: (2, 1, 0),           # ARGB8888
    0x34324258: (0, 1, 2),  # XBGR8888
    0x34324241: (0, 1, 2),  # ABGR8888
}
DISPLAY = 1
NEEDED = ("wl_shm", "wl_output", "ext_output_image_capture_source_manager_v1",
          "ext_image_copy_capture_manager_v1")


class CaptureError(RuntimeError):
    """This screen cannot be captured this way (now)."""


def _string(text):
    raw = text.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


class WaylandCapture:
    def __init__(self):
        self._sock = None
        self._map = None
        self._in = b""
        self._next_id = 2
        self._free_ids = []
        self._handlers = {}    # object id -> function(opcode, payload)
        self._globals = {}     # interface -> [name, ...]
        self._error = None     # why this session is over
        self._constraints = {"size": None, "formats": []}
        self._ready_constraints = None  # the last complete (size, formats)
        self._buffer = None    # (id, constraints, rgb offsets)
        self._fresh = False    # buffer has no content yet
        self._frame = None
        self._result = None    # "ready" or a failure reason
        try:
            self._connect()
        except (OSError, struct.error) as exc:
            self.close()
            raise CaptureError("Wayland connection failed: %s" % exc) from exc
        except BaseException:
            self.close()
            raise

    # -- wire ---------------------------------------------------------------
    def _new_id(self, handler):
        if self._free_ids:
            obj = self._free_ids.pop()
        else:
            obj, self._next_id = self._next_id, self._next_id + 1
        self._handlers[obj] = handler
        return obj

    def _send(self, obj, opcode, payload=b"", fd=None):
        message = struct.pack("=II", obj, (len(payload) + 8) << 16 | opcode) + payload
        if fd is None:
            self._sock.sendall(message)
        else:  # far below the socket buffer: never split
            socket.send_fds(self._sock, [message], [fd])

    def _dispatch(self, timeout):
        """Handle the events that arrive within `timeout`; False if none did."""
        if not select.select([self._sock], [], [], max(0.0, timeout))[0]:
            return False
        data = self._sock.recv(65536)
        if not data:
            raise CaptureError("the compositor closed the connection")
        self._in += data
        pos = 0
        while len(self._in) - pos >= 8:
            obj, word = struct.unpack_from("=II", self._in, pos)
            size = word >> 16
            if size < 8:
                raise CaptureError("malformed Wayland message")
            if len(self._in) - pos < size:
                break
            payload = self._in[pos + 8:pos + size]
            pos += size
            if obj == DISPLAY:
                self._on_display(word & 0xFFFF, payload)
            else:
                handler = self._handlers.get(obj)
                if handler is not None:  # None: destroyed on our side already
                    handler(word & 0xFFFF, payload)
        self._in = self._in[pos:]
        if self._error:
            raise CaptureError(self._error)
        return True

    def _wait(self, done, what):
        deadline = time.monotonic() + HANDSHAKE_TIMEOUT_S
        while not done():
            if not self._dispatch(deadline - time.monotonic()) \
                    and time.monotonic() >= deadline:
                raise CaptureError("no answer from the compositor (%s)" % what)

    def _on_display(self, opcode, payload):
        if opcode == 0:  # error(object, code, message): fatal for the connection
            obj, code, _length = struct.unpack_from("=III", payload)
            text = payload[12:].split(b"\0")[0].decode(errors="replace")
            self._error = "Wayland error %d on object %d: %s" % (code, obj, text)
        elif opcode == 1:  # delete_id: the id may be used again
            self._free_ids.append(struct.unpack("=I", payload)[0])

    # -- setup --------------------------------------------------------------
    def _connect(self):
        display = os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), display)
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(HANDSHAKE_TIMEOUT_S)
        self._sock.connect(path)

        self._registry = self._new_id(self._on_registry)
        self._send(DISPLAY, 1, struct.pack("=I", self._registry))
        synced = []
        callback = self._new_id(lambda _op, _data: synced.append(1))
        self._send(DISPLAY, 0, struct.pack("=I", callback))
        self._wait(lambda: synced, "registry")
        self._handlers.pop(callback)
        for interface in NEEDED:
            if not self._globals.get(interface):
                raise CaptureError("the compositor has no %s" % interface)
        if len(self._globals["wl_output"]) != 1:
            raise CaptureError("%d monitors" % len(self._globals["wl_output"]))

        self._shm = self._bind("wl_shm")
        output = self._bind("wl_output")
        sources = self._bind("ext_output_image_capture_source_manager_v1")
        manager = self._bind("ext_image_copy_capture_manager_v1")
        source = self._new_id(None)
        self._send(sources, 0, struct.pack("=II", source, output))
        self._session = self._new_id(self._on_session)
        self._send(manager, 0, struct.pack("=III", self._session, source, 0))  # 0: no cursor
        self._send(source, 0)
        self._wait(lambda: self._ready_constraints, "capture session")

    def _bind(self, interface):
        name = self._globals[interface][0]
        obj = self._new_id(None)
        self._send(self._registry, 0, struct.pack("=I", name) + _string(interface)
                   + struct.pack("=II", 1, obj))
        return obj

    def _on_registry(self, opcode, payload):
        name = struct.unpack_from("=I", payload)[0]
        if opcode == 0:
            length = struct.unpack_from("=I", payload, 4)[0]
            interface = payload[8:8 + length - 1].decode()
            self._globals.setdefault(interface, []).append(name)
            if interface == "wl_output" and self._ready_constraints:
                self._error = "a monitor was added"
        elif name in self._globals.get("wl_output", ()):
            self._error = "the monitor was removed"

    def _on_session(self, opcode, payload):
        if opcode == 0:
            self._constraints["size"] = struct.unpack("=II", payload)
        elif opcode == 1:
            self._constraints["formats"].append(struct.unpack("=I", payload)[0])
        elif opcode == 4:  # done: the batch is complete
            self._ready_constraints = (self._constraints["size"],
                                       tuple(self._constraints["formats"]))
            self._constraints = {"size": self._constraints["size"], "formats": []}
        elif opcode == 5:
            self._error = "the capture session was stopped"

    # -- capture ------------------------------------------------------------
    def _make_buffer(self):
        (width, height), formats = self._ready_constraints
        fmt = next((f for f in FORMATS if f in formats), None)
        if fmt is None or not width or not height:
            raise CaptureError("no usable pixel format (%s)" % (formats,))
        if self._buffer:
            self._send(self._buffer[0], 0)
            self._handlers.pop(self._buffer[0])
            self._drop_map()
            self._buffer = None
        size = width * height * 4
        # A nameless file in memory. Not os.memfd_create: the AppImage's Python
        # is built against an old glibc and lacks it.
        with tempfile.TemporaryFile(dir=os.environ.get("XDG_RUNTIME_DIR")) as fh:
            fh.truncate(size)
            self._map = mmap.mmap(fh.fileno(), size, prot=mmap.PROT_READ)
            pool = self._new_id(None)
            self._send(self._shm, 0, struct.pack("=Ii", pool, size), fh.fileno())
        buffer = self._new_id(None)
        self._send(pool, 0, struct.pack("=IiiiiI", buffer, 0, width, height, width * 4, fmt))
        self._send(pool, 1)
        self._handlers.pop(pool)
        self._buffer = (buffer, self._ready_constraints, FORMATS[fmt])
        self._fresh = True

    def _on_frame(self, opcode, payload):
        if opcode == 0 and struct.unpack("=I", payload)[0] != 0:
            self._error = "the monitor is rotated"
        elif opcode == 3:
            self._result = "ready"
        elif opcode == 4:
            self._result = struct.unpack("=I", payload)[0]

    def _request(self):
        if not self._buffer or self._buffer[1] != self._ready_constraints:
            self._make_buffer()
        self._result = None
        self._frame = self._new_id(self._on_frame)
        self._send(self._session, 0, struct.pack("=I", self._frame))
        self._send(self._frame, 1, struct.pack("=I", self._buffer[0]))
        if self._fresh:  # later frames only need what changed since the last one
            self._send(self._frame, 2, struct.pack("=iiii", 0, 0, *self._ready_constraints[0]))
        self._send(self._frame, 3)

    def grab(self, timeout):
        """Wait up to `timeout` s for a changed screen. Returns (pixels, width,
        height, rgb offsets) with 4 bytes per pixel, valid until the next call,
        or None when nothing changed (the request then stays open)."""
        deadline = time.monotonic() + timeout
        try:
            while True:
                if self._frame is None:
                    self._request()
                while self._result is None:
                    left = deadline - time.monotonic()
                    if not self._dispatch(left) and left <= 0:
                        return None
                self._send(self._frame, 0)
                self._handlers.pop(self._frame)
                self._frame = None
                if self._result == "ready":
                    self._fresh = False
                    (width, height), _formats = self._buffer[1]
                    return self._map, width, height, self._buffer[2]
                if self._result != 1 or time.monotonic() >= deadline:
                    raise CaptureError("capture failed (reason %s)" % self._result)
                # 1: the screen changed size; its new constraints are on their way
                self._dispatch(deadline - time.monotonic())
        except (OSError, struct.error) as exc:
            raise CaptureError("Wayland connection lost: %s" % exc) from exc

    def close(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self._drop_map()

    def _drop_map(self):
        if self._map is not None:
            try:
                self._map.close()
            except BufferError:
                pass  # someone still reads the last frame; freed with it
            self._map = None
