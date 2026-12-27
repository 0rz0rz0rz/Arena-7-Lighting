#!/usr/bin/env python3
"""Tells the daemon when the screen is locked or the computer goes to sleep. Stdlib only.

A small D-Bus client on the system bus, in its own thread, listening to logind:
  LockedHint       set by the lock screen (Noctalia, GNOME, KDE, ...)
  PrepareForSleep  sent before a suspend and after the resume
It holds a "delay" inhibitor, so a suspend waits (SLEEP_WAIT_S at most) until the lights are out.
Without logind it reports "awake and unlocked" forever.

  sessionwatch.py   print the state on every change (Ctrl+C ends it)
"""

import os
import select
import socket
import struct
import sys
import threading
import time

BUS_PATH = "/run/dbus/system_bus_socket"
CONNECT_TIMEOUT_S = 2.0
# Longest time a suspend is held back; logind itself stops waiting after 5 s.
SLEEP_WAIT_S = 2.0

LOGIND = "org.freedesktop.login1"
MANAGER_PATH = "/org/freedesktop/login1"
# The caller's own session; for a service started by the user manager, the user's graphical one.
SESSION_PATH = MANAGER_PATH + "/session/auto"
PROPERTIES = "org.freedesktop.DBus.Properties"
CALL, RETURN, ERROR, SIGNAL = 1, 2, 3, 4
MATCHES = (
    "type='signal',sender='%s',interface='%s.Manager',member='PrepareForSleep'" % (LOGIND, LOGIND),
    "type='signal',sender='%s',interface='%s',member='PropertiesChanged',arg0='%s.Session'"
    % (LOGIND, PROPERTIES, LOGIND),
)


def _pad(data, size):
    return data + b"\0" * (-len(data) % size)


def _string(text):
    raw = text.encode()
    return struct.pack("<I", len(raw)) + raw + b"\0"


def _signature(text):
    return bytes([len(text)]) + text.encode() + b"\0"


def _strings(*texts):
    body = b""
    for text in texts:
        body = _pad(body, 4) + _string(text)
    return body


def method_call(serial, dest, path, interface, member, *args):
    """A method call message; every argument is a string (all that is needed here)."""
    fields = b""
    values = [(1, "o", _string(path)), (2, "s", _string(interface)), (3, "s", _string(member)),
              (6, "s", _string(dest))]
    if args:
        values.append((8, "g", _signature("s" * len(args))))
    for code, kind, value in values:
        fields = _pad(fields, 8) + bytes([code]) + _signature(kind) + value
    body = _strings(*args)
    head = struct.pack("<cBBBIII", b"l", CALL, 0, 1, len(body), serial, len(fields))
    return _pad(head + fields, 8) + body


def parse_message(data):
    """(type, reply serial, member, body, order, length) of the first message in data, or None while it is
    incomplete."""
    if len(data) < 16:
        return None
    order = "<" if data[:1] == b"l" else ">"
    body_len, _serial, fields_len = struct.unpack_from(order + "III", data, 4)
    start = 16 + fields_len + (-fields_len % 8)
    if len(data) < start + body_len:
        return None
    reply_to, member = None, None
    pos, end = 16, 16 + fields_len
    while pos < end:
        code, sig_len = data[pos], data[pos + 1]
        kind = data[pos + 2:pos + 2 + sig_len]
        pos += 3 + sig_len
        if kind == b"g":
            pos += 2 + data[pos]
        else:
            pos += -pos % 4
            number, = struct.unpack_from(order + "I", data, pos)
            pos += 4
            if kind in (b"s", b"o"):
                if code == 3:
                    member = data[pos:pos + number].decode()
                pos += number + 1
            elif code == 5:
                reply_to = number
        pos += -pos % 8
    return data[1], reply_to, member, data[start:start + body_len], order, start + body_len


class SessionWatch:
    """`dark`: locked or going to sleep. `sleeping`: a suspend is waiting for let_sleep()."""

    def __init__(self, bus_path=BUS_PATH):
        self.locked = False
        self.sleeping = False
        self._bus_path = bus_path
        self._lock = threading.Lock()
        self._inhibitor = None  # fd; closing it lets a suspend go on
        self._deadline = None   # when to stop holding a suspend back
        self._serial = 0
        self._calls = {}        # serial -> what was asked
        self._data = b""
        self._sock = None
        self._wake_r, self._wake_w = os.pipe()
        self._thread = threading.Thread(target=self._run, name="session-watch", daemon=True)
        self._thread.start()

    @property
    def dark(self):
        return self.locked or self.sleeping

    def let_sleep(self):
        """The lights are out: a waiting suspend can go on."""
        with self._lock:
            fd, self._inhibitor, self._deadline = self._inhibitor, None, None
        if fd is not None:
            os.close(fd)

    def close(self):
        os.write(self._wake_w, b"x")
        self._thread.join(CONNECT_TIMEOUT_S * 2)
        self.let_sleep()
        if not self._thread.is_alive():
            os.close(self._wake_r)
            os.close(self._wake_w)

    # ------------------------------------------------------------ the thread
    def _run(self):
        try:
            self._connect()
            while self._wait():
                pass
        except (OSError, ValueError, IndexError, struct.error) as exc:
            print("screen lock and sleep are not watched: %s" % (exc or type(exc).__name__), file=sys.stderr)
        finally:
            # Nobody would report the unlock any more: do not stay dark.
            self.locked = self.sleeping = False
            self.let_sleep()
            if self._sock is not None:
                self._sock.close()

    def _connect(self):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self._sock.settimeout(CONNECT_TIMEOUT_S)
        self._sock.connect(self._bus_path)
        uid = str(os.getuid()).encode().hex().encode()
        self._handshake(b"\0AUTH EXTERNAL " + uid, b"OK")
        self._handshake(b"NEGOTIATE_UNIX_FD", b"AGREE_UNIX_FD")
        self._sock.sendall(b"BEGIN\r\n")
        bus = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
        self._call("hello", *bus, "Hello")
        for match in MATCHES:
            self._call("match", *bus, "AddMatch", match)
        self._ask_locked()
        self._inhibit()

    def _handshake(self, line, expected):
        self._sock.sendall(line + b"\r\n")
        answer = b""
        while not answer.endswith(b"\r\n"):
            part = self._sock.recv(256)
            if not part:
                raise OSError("the system bus closed the connection")
            answer += part
        if not answer.startswith(expected):
            raise OSError("the system bus answered %r" % answer)

    def _call(self, what, *args):
        self._serial += 1
        self._calls[self._serial] = what
        self._sock.sendall(method_call(self._serial, *args))

    def _ask_locked(self):
        self._call("locked", LOGIND, SESSION_PATH, PROPERTIES, "Get", LOGIND + ".Session", "LockedHint")

    def _inhibit(self):
        self._call("inhibit", LOGIND, MANAGER_PATH, LOGIND + ".Manager", "Inhibit",
                   "sleep", "Arena 7 Lighting", "Fade the lights out", "delay")

    def _wait(self):
        """Handle what arrives next; False when close() was called."""
        with self._lock:
            deadline = self._deadline
        timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
        ready, _, _ = select.select([self._sock, self._wake_r], [], [], timeout)
        if self._wake_r in ready:
            return False
        if not ready:
            self.let_sleep()  # the lights took too long (speaker unplugged?)
            return True
        data, fds, _flags, _addr = socket.recv_fds(self._sock, 65536, 4)
        if not data:
            raise OSError("the system bus closed the connection")
        self._data += data
        while (message := parse_message(self._data)) is not None:
            kind, reply_to, member, body, order, length = message
            self._data = self._data[length:]
            if kind == SIGNAL:
                self._signal(member, body, order)
            elif kind in (RETURN, ERROR):
                fds = self._reply(self._calls.pop(reply_to, None), kind == RETURN, body, order, fds)
        for fd in fds:
            os.close(fd)
        return True

    def _signal(self, member, body, order):
        if member == "PropertiesChanged":
            self._ask_locked()  # of whichever session changed; ask about our own
        elif member == "PrepareForSleep":
            sleeping = struct.unpack_from(order + "I", body)[0] != 0
            with self._lock:
                self._deadline = time.monotonic() + SLEEP_WAIT_S if sleeping else None
                holding = self._inhibitor is not None
            self.sleeping = sleeping
            if not sleeping and not holding:
                self._inhibit()  # for the next suspend

    def _reply(self, what, ok, body, order, fds):
        if what == "locked":
            # A variant holding a boolean: signature "b", padding, value.
            self.locked = ok and struct.unpack_from(order + "I", body, 4)[0] != 0
        elif what == "inhibit" and ok and fds:
            with self._lock:
                self._inhibitor, old = fds[0], self._inhibitor
            if old is not None:
                os.close(old)
            return fds[1:]
        return fds


if __name__ == "__main__":
    watch, last = SessionWatch(), None
    try:
        while True:
            state = (watch.locked, watch.sleeping, watch._inhibitor is not None)
            if state != last:
                print("locked=%s sleeping=%s holds a suspend=%s" % state, flush=True)
                last = state
            if watch.sleeping:
                watch.let_sleep()
            time.sleep(0.05)
    except KeyboardInterrupt:
        watch.close()
