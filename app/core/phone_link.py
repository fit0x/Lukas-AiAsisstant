"""core/phone_link.py — the PC end of the link to Lukas on the phone.

The phone reaches this PC one of two ways. Everything is AES-256-GCM with keys
made from the pairing code, so nobody on the way can read it or give the phone
or the PC an order.

Directly, when they share a network (the phone's own hotspot, for example):
    phone -> PC   "LKS1" + 16 random bytes (C)
    PC -> phone   16 random bytes (S)
    then frames: 4-byte length + AES-GCM(JSON), nonce = frame counter
The same port serves the app file (/lukas.apk) while pairing is open, and
answers the phone's "where are you?" broadcast.

From anywhere, through a public MQTT relay, on topics only the two can name:
    phone -> .../up     "H" + C
    PC    -> .../down   "S" + C + S
    both ways           "F" + C + 8-byte counter + AES-GCM(JSON)
The counter must grow, so a recorded message played again is ignored.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import struct
from collections import OrderedDict
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.mqtt import Mqtt

ROOT = Path(__file__).resolve().parent.parent.parent
STATE = ROOT / "data" / "phone_link.json"
APK = ROOT / "phone" / "Lukas.apk"
PORT = int(os.environ.get("LUKAS_PHONE_PORT", 8766))
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"       # no 0/O, 1/I/L
MAX_FRAME = 2_000_000
PAIR_WINDOW = 600                                  # seconds the app can be downloaded
RELAYS = (("broker.emqx.io", 8883, True), ("broker.hivemq.com", 8883, True))     # host, port, TLS


def normalise(code: str) -> str:
    return "".join(c for c in code.upper() if c in ALPHABET)


def master_key(code: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", normalise(code).encode(), b"lukas-phone-link-v1", 100_000, 32)


def _direction_key(master: bytes, label: bytes, c: bytes, s: bytes) -> bytes:
    return hmac.new(master, label + c + s, hashlib.sha256).digest()


def relay_topic(master: bytes) -> str:
    return "lukas/" + hmac.new(master, b"topic", hashlib.sha256).hexdigest()[:32]


def _exact(sock, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        part = sock.recv(n - len(buf))
        if not part:
            raise ConnectionError("closed")
        buf += part
    return buf


class Channel:
    """One encrypted connection."""

    def __init__(self, sock, send_key: bytes, recv_key: bytes):
        self.sock = sock
        self._tx, self._rx = AESGCM(send_key), AESGCM(recv_key)
        self._tx_n = self._rx_n = 0
        self._lock = threading.Lock()

    def send(self, msg: dict) -> None:
        data = json.dumps(msg, ensure_ascii=False).encode()
        with self._lock:
            box = self._tx.encrypt(self._tx_n.to_bytes(12, "big"), data, None)
            self._tx_n += 1
            self.sock.sendall(struct.pack(">I", len(box)) + box)

    def recv(self) -> dict:
        n = struct.unpack(">I", _exact(self.sock, 4))[0]
        if n > MAX_FRAME:
            raise ConnectionError("frame too large")
        data = self._rx.decrypt(self._rx_n.to_bytes(12, "big"), _exact(self.sock, n), None)
        self._rx_n += 1
        return json.loads(data)

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class RelayChannel:
    """One encrypted session through a relay."""

    def __init__(self, mq: Mqtt, topic: str, c: bytes, send_key: bytes, recv_key: bytes):
        self.mq, self.topic, self.c = mq, topic, c
        self._tx, self._rx = AESGCM(send_key), AESGCM(recv_key)
        self._tx_n, self._rx_n = 0, -1
        self._lock = threading.Lock()
        self.closed = False

    def send(self, msg: dict) -> None:
        if self.closed:
            raise OSError("closed")
        data = json.dumps(msg, ensure_ascii=False).encode()
        with self._lock:
            n = self._tx_n
            self._tx_n += 1
            box = self._tx.encrypt(n.to_bytes(12, "big"), data, None)
            self.mq.publish(self.topic, b"F" + self.c + n.to_bytes(8, "big") + box)

    def open(self, rest: bytes) -> dict | None:
        """The message in a frame (counter + box), or None if it is forged or old."""
        n = int.from_bytes(rest[:8], "big")
        if len(rest) < 24 or n <= self._rx_n:
            return None
        try:
            data = self._rx.decrypt(n.to_bytes(12, "big"), rest[8:], None)
        except Exception:
            return None
        self._rx_n = n
        return json.loads(data)

    def close(self) -> None:
        self.closed = True


class PhoneLink:
    def __init__(self, hello=None, ask_pc=None, log=print, state: Path = STATE, port: int = PORT,
                 relays=RELAYS):
        self.state, self.port, self.log = state, port, log
        self.relays = tuple(relays)
        self._relay_links: set = set()
        self.hello = hello or (lambda: {})          # what a paired phone needs to run on its own
        self.ask_pc = ask_pc                        # (text, confirm) -> answer, for requests from the phone
        self.channel: Channel | RelayChannel | None = None
        self.device = ""
        self._pair_until = 0.0
        self._waiting: dict[int, list] = {}
        self._next = 0
        self._count = threading.Lock()
        self._viewed = 0.0                          # when the phone last looked at this screen
        self._failures: dict[str, list] = {}
        self._server = None

    # ── pairing code ────────────────────────────────────────────────────────
    def code(self, fresh: bool = False) -> str:
        try:
            saved = json.loads(self.state.read_text(encoding="utf-8"))["code"]
        except (OSError, ValueError, KeyError):
            saved = ""
        if saved and not fresh:
            return saved
        raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
        saved = "-".join(raw[i:i + 4] for i in range(0, 12, 4))
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(json.dumps({"code": saved}), encoding="utf-8")
        return saved

    def paired(self) -> bool:
        return self.state.is_file()

    def open_pairing(self) -> str:
        self._pair_until = time.time() + PAIR_WINDOW
        return self.code()

    def forget(self) -> None:
        self.state.unlink(missing_ok=True)
        self._pair_until = 0
        if self.channel:
            self.channel.close()
            self.channel = None
        for mq in list(self._relay_links):          # the topics come from the code, so reconnect
            mq.close()

    # ── server ──────────────────────────────────────────────────────────────
    def start(self) -> bool:
        if self._server:
            return True
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("0.0.0.0", self.port))
            s.listen(8)
        except OSError as e:
            self.log(f"SYS: The phone link could not start on port {self.port}: {e}")
            return False
        self._server = s
        threading.Thread(target=self._accept, daemon=True, name="phone-link").start()
        threading.Thread(target=self._discovery, daemon=True, name="phone-find").start()
        for relay in self.relays:
            threading.Thread(target=self._relay, args=relay, daemon=True, name="phone-relay").start()
        return True

    def stop(self) -> None:
        server, self._server = self._server, None
        for thing in (server, self.channel, *list(self._relay_links)):
            if thing:
                try:
                    thing.close()
                except OSError:
                    pass
        self.channel = None

    def _discovery(self) -> None:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            u.bind(("0.0.0.0", self.port))
            while self._server:
                data, who = u.recvfrom(64)
                if data == b"LUKAS?" and (self.paired()):
                    u.sendto(b"LUKAS!", who)
        except OSError:
            pass

    def _accept(self) -> None:
        while self._server:
            try:
                conn, addr = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn, addr[0]), daemon=True).start()

    def _serve(self, conn, ip: str) -> None:
        ch = None
        try:
            conn.settimeout(15)
            start = _exact(conn, 4)
            if start == b"GET ":
                return self._serve_app(conn)
            recent = [t for t in self._failures.get(ip, []) if time.time() - t < 60]
            if start != b"LKS1" or len(recent) >= 5 or not self.paired():
                return
            c, s = _exact(conn, 16), secrets.token_bytes(16)
            conn.sendall(s)
            master = master_key(self.code())
            ch = Channel(conn, _direction_key(master, b"p2c", c, s), _direction_key(master, b"c2p", c, s))
            try:
                first = ch.recv()                   # fails unless the phone has the code
            except Exception:
                self._failures[ip] = recent + [time.time()]
                raise
            if first.get("type") != "hello":
                return
            self._admit(ch, first, "directly")
            conn.settimeout(1200)                   # a sleeping phone only speaks every 9 minutes
            while True:
                self._handle(ch, ch.recv())
        except Exception as e:
            if ch is not None and ch is self.channel:
                self.log(f"SYS: Phone disconnected ({type(e).__name__}).")
        finally:
            if ch is not None and ch is self.channel:
                self._lost()
            conn.close()

    def _admit(self, ch, first: dict, how: str) -> None:
        """A phone proved it has the code: it is now the phone."""
        old, self.channel = self.channel, ch
        if old and old is not ch:
            old.close()
        self.device = str(first.get("name", "phone"))[:40]
        self._pair_until = 0
        ch.send({"type": "welcome", **self.hello()})
        self.log(f"SYS: Phone connected {how} — {self.device}.")

    def _lost(self) -> None:
        self.channel = None
        for slot in list(self._waiting.values()):
            slot[1] = (False, "The phone disconnected.")
            slot[0].set()

    # ── through a relay ─────────────────────────────────────────────────────
    def _relay(self, host: str, port: int, tls: bool) -> None:
        wait = 2
        while self._server:
            if not self.paired():
                time.sleep(1)
                continue
            mq = None
            try:
                mq = Mqtt(host, port, tls)
                self._relay_links.add(mq)
                wait = 2
                self._relay_session(mq, self.code())
            except Exception as e:
                if self._server:
                    print(f"[Phone] relay {host}: {type(e).__name__}: {e}")
            finally:
                if mq:
                    self._relay_links.discard(mq)
                    if isinstance(self.channel, RelayChannel) and self.channel.mq is mq:
                        self.log("SYS: Phone disconnected (the relay connection dropped).")
                        self._lost()
                    mq.close()
            time.sleep(wait)
            wait = min(30, wait * 2)

    def _relay_session(self, mq: Mqtt, code: str) -> None:
        master = master_key(code)
        topic = relay_topic(master)
        mq.subscribe(topic + "/up")
        sessions: OrderedDict = OrderedDict()           # C -> RelayChannel, newest last
        pinged = time.time()
        while self._server and self.paired() and self.code() == code:
            data = mq.receive(5)
            if time.time() - pinged > 25:
                mq.ping()
                pinged = time.time()
            if time.time() - mq.heard > 80:
                raise ConnectionError("the relay went quiet")
            if not data or len(data) < 17:
                continue
            kind, c = data[:1], data[1:17]
            if kind == b"H" and len(data) == 17 and c not in sessions:
                s = secrets.token_bytes(16)
                sessions[c] = RelayChannel(mq, topic + "/down", c, _direction_key(master, b"p2c", c, s),
                                           _direction_key(master, b"c2p", c, s))
                while len(sessions) > 16:
                    sessions.popitem(last=False)
                mq.publish(topic + "/down", b"S" + c + s)
            elif kind == b"F" and c in sessions:
                ch = sessions[c]
                msg = ch.open(data[17:])
                if msg is None:
                    continue
                if msg.get("type") == "hello" and ch is not self.channel and not ch.closed:
                    self._admit(ch, msg, "over the internet")
                elif ch is self.channel:
                    self._handle(ch, msg)

    def _serve_app(self, conn) -> None:
        line = conn.recv(2048).split(b"\r\n", 1)[0]
        ok = time.time() < self._pair_until and line.startswith(b"/lukas.apk ") and APK.is_file()
        if not ok:
            conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        data = APK.read_bytes()
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/vnd.android.package-archive\r\n"
                     b"Content-Disposition: attachment; filename=Lukas.apk\r\nConnection: close\r\n"
                     b"Content-Length: %d\r\n\r\n" % len(data))
        conn.sendall(data)
        time.sleep(0.5)

    def _handle(self, ch: Channel, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "ping":
            ch.send({"type": "pong"})
        elif kind == "res":
            slot = self._waiting.get(msg.get("id"))
            if slot:
                slot[1] = (bool(msg.get("ok")), str(msg.get("result", "")))
                slot[0].set()
        elif kind == "req":                         # the phone asks the PC to do something
            threading.Thread(target=self._from_phone, args=(ch, msg), daemon=True).start()

    def _from_phone(self, ch: Channel, msg: dict) -> None:
        if msg.get("tool") == "pc_frame":
            return self._send_screen(ch, msg)
        try:
            if msg.get("tool") == "pc_tasks":
                ok, out = True, _tasks(msg.get("args") or {})
            elif msg.get("tool") != "ask_pc" or not self.ask_pc:
                ok, out = False, "The PC cannot do that."
            else:
                text = str((msg.get("args") or {}).get("text", ""))[:4000]
                self.log(f"PHONE: {text}")
                ok, out = True, str(self.ask_pc(text, self.approve_on_phone))
        except Exception as e:
            ok, out = False, f"The PC could not do it: {e}"
        try:
            ch.send({"type": "res", "id": msg.get("id"), "ok": ok, "result": out[:12000]})
        except OSError:
            pass

    def _send_screen(self, ch, msg: dict) -> None:
        """One picture of this PC's screen, for the paired phone."""
        args = msg.get("args") or {}
        try:
            from core import screen_share
            if time.time() - self._viewed > 30:
                self.log("SYS: Your phone is viewing this PC's screen.")
            self._viewed = time.time()
            width = max(320, min(1920, int(args.get("max", 1440))))
            quality = max(25, min(80, int(args.get("q", 60))))
            ok, out = True, base64.b64encode(screen_share.grab(width, quality)).decode()
        except Exception as e:
            ok, out = False, f"The PC screen could not be captured (is it locked?): {e}"
        try:
            ch.send({"type": "res", "id": msg.get("id"), "ok": ok, "result": out})
        except OSError:
            pass

    # ── asking the phone ────────────────────────────────────────────────────
    def relayed(self) -> bool:
        return isinstance(self.channel, RelayChannel)

    def approve_on_phone(self, what: str) -> bool:
        """True only when the user pressed CONFIRM on the phone."""
        ok, answer = self.call("confirm", {"text": what}, 120)
        return ok and answer == "true"

    def call(self, tool: str, args: dict | None = None, timeout: float = 45) -> tuple[bool, str]:
        """Run a tool on the phone and wait for its answer."""
        ch = self.channel
        if ch is None:
            return False, "The phone is not connected. Open Lukas on the phone and check that both have internet."
        with self._count:
            self._next += 1
            n = self._next
        slot = self._waiting[n] = [threading.Event(), (False, "The phone did not answer in time.")]
        try:
            ch.send({"type": "req", "id": n, "tool": tool, "args": args or {}})
            slot[0].wait(timeout)
            return slot[1]
        except OSError:
            return False, "The phone disconnected."
        finally:
            self._waiting.pop(n, None)


def addresses() -> list[str]:
    """This PC's addresses on the home network, most likely first."""
    found = []
    try:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.connect(("8.8.8.8", 80))              # nothing is sent: this only picks the network card
        found.append(u.getsockname()[0])
        u.close()
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if a.startswith(("192.168.", "10.", "172."))] or found


# ── the one the app uses ────────────────────────────────────────────────────
_link: PhoneLink | None = None


def _hello() -> dict:
    """What the phone needs to talk by itself. Sent only over the encrypted link."""
    from memory import config_manager as cm
    keys = cm.load_api_keys()
    return {"gemini_key": keys.get("gemini_api_key", ""), "voice": cm.get_voice(),
            "assistant": keys.get("assistant_name") or "Lukas", "user": keys.get("user_name", ""),
            "model": "models/gemini-3.1-flash-live-preview"}


def _tasks(args: dict) -> str:
    """This PC's background tasks for the paired phone, after pausing, resuming or stopping one if asked."""
    from core.tasks import ACTIVE, desktop
    engine = desktop.engine()
    if engine is None:
        return "[]"
    if args.get("action") in ("pause", "resume", "cancel"):
        getattr(engine, args["action"])(str(args.get("id", "")))
    return json.dumps([{
        "id": t["id"], "title": t["title"], "status": t["status"], "active": t["status"] in ACTIVE,
        "used": f"{t['used']['seconds'] / 60:.0f} of {t['budget']['minutes']} min",
        "last": next((e["text"][:200] for e in reversed(t.get("events") or []) if e["kind"] != "state"), "")}
        for t in engine.list(12)], ensure_ascii=False)


def _ask_pc(text: str, confirm) -> str:
    """Do a request from the phone with the same text agent Telegram uses; anything
    risky is asked on the phone that sent it."""
    from core import lukas_bridge
    from lukas.agent import agent
    from lukas.hub import hub

    async def run():
        async def on_event(event):
            if event.get("type") == "approval" and event.get("channel") == "phone":
                import asyncio
                what = f"{event['tool']}: {json.dumps(event['args'], ensure_ascii=False)[:600]}\n{event.get('reason', '')}"
                hub.answer(event["id"], await asyncio.to_thread(confirm, what))
        hub.listeners.append(on_event)
        hub.screens += 1
        try:
            answer, _private = await agent.run(text, "phone")
            return answer
        finally:
            hub.listeners.remove(on_event)
            hub.screens -= 1

    return lukas_bridge.submit(run()).result(300)


def link(log=print) -> PhoneLink:
    global _link
    if _link is None:
        _link = PhoneLink(hello=_hello, ask_pc=_ask_pc, log=log)
    return _link


def start_if_paired(ui) -> None:
    if STATE.is_file():
        link(ui.write_log).start()
