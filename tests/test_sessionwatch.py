"""sessionwatch.py against a fake system bus: a socket that speaks just enough D-Bus. The real bus and the
real lock state are never touched.
"""

import io
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arena-7-lighting-app"))

import sessionwatch as sw  # noqa: E402


def message(kind, body=b"", signature=None, member=None, reply_to=None):
    fields = b""
    values = []
    if member:
        values.append((3, "s", sw._string(member)))
    if reply_to:
        values.append((5, "u", struct.pack("<I", reply_to)))
    if signature:
        values.append((8, "g", sw._signature(signature)))
    for code, sig, value in values:
        fields = sw._pad(fields, 8) + bytes([code]) + sw._signature(sig) + value
    head = struct.pack("<cBBBIII", b"l", kind, 0, 1, len(body), 1, len(fields))
    return sw._pad(head + fields, 8) + body


class FakeLogind:
    def __init__(self, path):
        self.locked, self.inhibitors, self.conn = False, [], None
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(1)
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        self.conn, _ = self.server.accept()
        for answer in (b"OK 1234\r\n", b"AGREE_UNIX_FD\r\n", None):
            line = b""
            while not line.endswith(b"\r\n"):
                line += self.conn.recv(1)
            if answer:
                self.conn.sendall(answer)
        data = b""
        while part := self.conn.recv(4096):
            data += part
            while parsed := sw.parse_message(data):
                _kind, _reply, member, _body, _order, length = parsed
                serial, = struct.unpack_from("<I", data, 8)
                data = data[length:]
                if member == "Get":
                    self.conn.sendall(message(sw.RETURN, b"\1b\0\0" + struct.pack("<I", self.locked), "v",
                                              reply_to=serial))
                elif member == "Inhibit":
                    mine, theirs = os.pipe()
                    self.inhibitors.append(mine)
                    socket.send_fds(self.conn, [message(sw.RETURN, struct.pack("<I", 0), "h", reply_to=serial)],
                                    [theirs])
                    os.close(theirs)
                else:
                    self.conn.sendall(message(sw.RETURN, reply_to=serial))

    def lock(self, locked):
        self.locked = locked
        self.conn.sendall(message(sw.SIGNAL, member="PropertiesChanged"))

    def sleep(self, sleeping, split=False):
        data = message(sw.SIGNAL, struct.pack("<I", sleeping), "b", member="PrepareForSleep")
        for part in ([data[:20], data[20:]] if split else [data]):
            self.conn.sendall(part)
            time.sleep(0.02)

    def close(self):
        self.thread.join(2)
        for thing in (self.server, self.conn):
            thing.close()
        for fd in self.inhibitors:
            os.close(fd)

    def released(self, index):
        """The other end of this inhibitor is closed."""
        os.set_blocking(self.inhibitors[index], False)
        try:
            return os.read(self.inhibitors[index], 1) == b""
        except BlockingIOError:
            return False


class SessionWatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="arena-bus-")
        self.addCleanup(folder.cleanup)
        self.logind = FakeLogind(folder.name + "/bus")
        self.addCleanup(self.logind.close)
        self.watch = sw.SessionWatch(folder.name + "/bus")
        self.addCleanup(lambda: self.watch._thread.is_alive() and self.watch.close())
        self.until(lambda: self.watch._inhibitor is not None)

    def until(self, condition):
        end = time.monotonic() + 3
        while not condition():
            self.assertLess(time.monotonic(), end, "did not happen")
            time.sleep(0.005)

    def test_lock_and_unlock(self):
        self.assertFalse(self.watch.dark)
        self.logind.lock(True)
        self.until(lambda: self.watch.dark)
        self.logind.lock(False)
        self.until(lambda: not self.watch.dark)

    def test_suspend_is_held_until_let_sleep_and_again_next_time(self):
        self.logind.sleep(True, split=True)
        self.until(lambda: self.watch.sleeping)
        self.assertFalse(self.logind.released(0))
        self.watch.let_sleep()
        self.assertTrue(self.logind.released(0))
        self.logind.sleep(False)
        self.until(lambda: not self.watch.sleeping and len(self.logind.inhibitors) == 2)
        self.assertFalse(self.logind.released(1))

    def test_suspend_is_not_held_for_long(self):
        with patch.object(sw, "SLEEP_WAIT_S", 0.1):
            self.logind.sleep(True)
            self.until(lambda: self.logind.released(0))

    def test_lost_bus_means_unlocked(self):
        self.logind.lock(True)
        self.until(lambda: self.watch.dark)
        with patch.object(sys, "stderr", io.StringIO()) as log:
            self.logind.conn.shutdown(socket.SHUT_RDWR)
            self.until(lambda: not self.watch._thread.is_alive())
        self.assertFalse(self.watch.dark)
        self.assertIn("not watched", log.getvalue())

    def test_no_bus(self):
        with patch.object(sys, "stderr", io.StringIO()):
            watch = sw.SessionWatch("/nonexistent/bus")
            watch._thread.join(2)
        self.assertFalse(watch.dark)
        watch.close()


if __name__ == "__main__":
    unittest.main()
