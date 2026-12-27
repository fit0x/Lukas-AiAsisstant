"""core/mqtt.py — just enough MQTT 3.1.1 to pass the phone link through a public relay.

Only what the link uses: connect, subscribe to one topic, publish and receive
(at most once), and ping. Everything sent through it is already encrypted by
core/phone_link.py; the TLS here protects the trip to the relay.
"""
from __future__ import annotations

import secrets
import select
import socket
import ssl
import struct
import threading
import time

MAX_PACKET = 2_000_000


def _text(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">H", len(b)) + b


def packet(head: int, body: bytes) -> bytes:
    n, size = len(body), bytearray()
    while True:
        n, digit = n >> 7, n & 127
        size.append(digit | (128 if n else 0))
        if not n:
            return bytes([head]) + bytes(size) + body


class Mqtt:
    def __init__(self, host: str, port: int, tls: bool = True, timeout: float = 12):
        sock = socket.create_connection((host, port), timeout=timeout)
        if tls:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        self.sock = sock
        self._lock = threading.Lock()
        self.heard = time.time()
        self._send(packet(0x10, _text("MQTT") + bytes([4, 2]) + struct.pack(">H", 90)
                          + _text("lk" + secrets.token_hex(10))))
        kind, body = self._read()
        if kind != 0x20 or len(body) < 2 or body[1]:
            raise ConnectionError("the relay refused the connection")

    def _send(self, data: bytes) -> None:
        with self._lock:
            self.sock.sendall(data)

    def _exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            with self._lock:                    # a TLS socket is not safe to read and write at once
                part = self.sock.recv(n - len(buf))
            if not part:
                raise ConnectionError("the relay closed the connection")
            buf += part
        return buf

    def _read(self) -> tuple[int, bytes]:
        head = self._exact(1)[0]
        size = shift = 0
        while True:
            b = self._exact(1)[0]
            size |= (b & 127) << shift
            shift += 7
            if not b & 128:
                break
            if shift > 21:
                raise ConnectionError("bad packet from the relay")
        if size > MAX_PACKET:
            raise ConnectionError("packet too large")
        body = self._exact(size)
        self.heard = time.time()
        return head & 0xF0, body

    def subscribe(self, topic: str) -> None:
        self._send(packet(0x82, struct.pack(">H", 1) + _text(topic) + b"\x00"))
        kind, body = self._read()
        if kind != 0x90 or body[-1:] == b"\x80":
            raise ConnectionError("the relay refused the subscription")

    def publish(self, topic: str, payload: bytes) -> None:
        self._send(packet(0x30, _text(topic) + payload))

    def ping(self) -> None:
        self._send(packet(0xC0, b""))

    def receive(self, wait: float) -> bytes | None:
        """The next published payload, or None if nothing came within `wait` seconds."""
        pending = getattr(self.sock, "pending", lambda: 0)()
        if not pending and not select.select([self.sock], [], [], wait)[0]:
            return None
        kind, body = self._read()
        if kind != 0x30:
            return None                                     # a ping reply
        n = struct.unpack(">H", body[:2])[0]
        return body[2 + n:]

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
