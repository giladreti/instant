"""Keeps the SDK's networks running for programs that come and go: the web page makes every preview in a process of its own, and opening a
network takes seconds. Such a program finds the keeper by the socket that the environment's INSTANT_NETWORKS names, says which network it
wants, and then sends inputs and gets outputs, as with a network of its own. See sdknet."""
import contextlib
import json
import os
import socket
import threading
import time

from . import system

SOCKET = "INSTANT_NETWORKS"
MOST, IDLE = 3, 300                            # networks that wait for the next program, and for how many seconds
PATIENCE = 5                                   # seconds to wait for a network that another program is using, before a second one is opened


class Link:
    """A network at the keeper"""

    def __init__(self, socket, sizes):
        self.socket, self.file, self.size = socket, socket.makefile("rwb"), sizes[1]

    def _read(self, n):
        good = self.file.read(1)
        data = self.file.read(n if good == b"+" else -1)
        if good != b"+" or len(data) < n:
            raise ValueError(data.decode(errors="replace") if good == b"-" else "the web page's program that keeps the networks has ended")
        return data

    def run(self, data):
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):       # _read says why
            self.file.write(data)
            self.file.flush()
        return self._read(self.size)

    def close(self):
        with contextlib.suppress(OSError):
            self.file.close()
        self.socket.close()


def ask(sizes, *key):
    """The keeper's network, or None where there is no keeper. sizes: bytes of its input and output; key: the arguments of sdknet.Network"""
    path = os.environ.get(SOCKET)
    if not path or system.WINDOWS:
        return None
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(path)
    except OSError:                            # it has ended
        s.close()
        return None
    link = Link(s, sizes)
    try:
        link.file.write(json.dumps(key).encode() + b"\n")
        link.file.flush()
        link._read(0)
    except BaseException:
        link.close()
        raise
    return link


class Keeper:
    def __init__(self, path, start, idle=IDLE):
        """path: of the socket, in a folder that only the user can enter; start: sdknet.Network"""
        self.path, self.start, self.idle = str(path), start, idle
        self.free, self.busy, self.change, self.over = {}, [], threading.Condition(), False          # key -> (network, since when), oldest first
        if system.WINDOWS:                     # no networks of the SDK there, and none of these sockets
            self.server = contextlib.nullcontext()
            self.server.close = lambda: None
            return
        self.server = socket.create_server(self.path, family=socket.AF_UNIX)
        for work in self._accept, self._tidy:
            threading.Thread(target=work, daemon=True).start()

    def _accept(self):
        while not self.over:
            with contextlib.suppress(OSError):                # also when it is closed
                threading.Thread(target=self._serve, args=[self.server.accept()[0]], daemon=True).start()

    def _tidy(self):
        with self.change:
            while not self.over:
                late = time.monotonic() - self.idle
                for key in [k for i, (k, (_, since)) in enumerate(self.free.items()) if since < late or i < len(self.free) - MOST]:
                    self.free.pop(key)[0].close()
                self.change.wait(min(self.idle, 5))

    def _take(self, key):
        with self.change:
            self.change.wait_for(lambda: key in self.free or key not in self.busy, PATIENCE)
            network = self.free.pop(key, [None])[0]
            self.busy.append(key)
        return network

    def _give(self, key, network):
        with self.change:
            self.busy.remove(key)
            if network and (self.over or key in self.free or network.process.poll() is not None):
                network.close()
            elif network:
                self.free[key] = network, time.monotonic()
            self.change.notify_all()

    def _serve(self, connection):
        with connection, connection.makefile("rwb") as f:
            with contextlib.suppress(OSError):                # the program may be stopped at any time
                sdk, model, size, iso = json.loads(f.readline() or "[0, 0, [], 0]")
                if not sdk:
                    return
                key = sdk, model, tuple(size), iso
                network = self._take(key)
                try:
                    network = network or self.start(*key)
                    f.write(b"+")
                    f.flush()
                    while len(data := f.read(network.sizes[0])) == network.sizes[0]:
                        f.write(b"+" + network.run(data))
                        f.flush()
                except ValueError as e:
                    f.write(b"-" + str(e).encode())
                    f.flush()
                finally:
                    self._give(key, network)

    def close(self):
        with self.change:
            self.over = True
            self.server.close()
            for network, _ in self.free.values():
                network.close()
            self.free.clear()
            self.change.notify_all()
